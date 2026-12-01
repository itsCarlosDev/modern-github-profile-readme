#!/usr/bin/env python3
"""Generate and safely install a GitHub profile README from profile.json."""

from __future__ import annotations

import argparse
import base64
import html
import json
import math
import re
import shutil
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from pathlib import PureWindowsPath


ROOT = Path(__file__).resolve().parent
START = "<!-- profile-readme-cards:start -->"
END = "<!-- profile-readme-cards:end -->"
CARDS_START = "<!-- profile-readme-cards:projects:start -->"
CARDS_END = "<!-- profile-readme-cards:projects:end -->"
PRESENTATION_START = "<!-- profile-readme-cards:presentation:start -->"
PRESENTATION_END = "<!-- profile-readme-cards:presentation:end -->"
TEMPLATE_URL = "https://github.com/itsCarlosDev/modern-github-profile-readme"
SOURCE_URL = "https://github.com/itsCarlosDev/itsCarlosDev"
ASSET_PREFIX = "assets/profile-readme-cards"
MANIFEST = ".profile-readme-cards-manifest.json"
SVG_NS = "http://www.w3.org/2000/svg"
SVG_TAGS = {"svg", "g", "path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "defs", "linearGradient", "radialGradient", "stop", "clipPath"}
SVG_ATTRS = {"id", "viewBox", "x", "y", "width", "height", "cx", "cy", "r", "rx", "ry", "d", "points", "fill", "fill-rule", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-dashoffset", "opacity", "fill-opacity", "stroke-opacity", "offset", "stop-color", "stop-opacity", "gradientUnits", "gradientTransform", "transform", "clip-path"}
DEFAULT_COLORS = {
    "dark": {"background": "#111922", "border": "#2B3D4B", "surface": "#1A2B39", "title": "#F3F7FA", "body": "#B4C2CC", "eyebrow": "#8EAAB8", "accent": "#55C7BE", "tag_background": "#202F3C", "tag_text": "#C7D4DE"},
    "light": {"background": "#F8FAFC", "border": "#CAD6E0", "surface": "#E8F3F7", "title": "#172432", "body": "#425567", "eyebrow": "#52697A", "accent": "#148B8E", "tag_background": "#ECF1F5", "tag_text": "#3F5060"},
}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value.lower()).strip("-")


def checked_url(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 or char.isspace() or char == "\\" for char in value):
        raise ValueError(f"{field} must be a full HTTPS URL without whitespace")
    url = value.strip()
    try:
        parsed = urllib.parse.urlparse(url)
        _ = parsed.port
    except ValueError as error:
        raise ValueError(f"Invalid URL in {field}: {error}") from error
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError(f"{field} must be a full HTTPS URL with a host")
    return url


def validate_config(config: object) -> dict:
    if not isinstance(config, dict):
        raise ValueError("The config root must be a JSON object")
    for field in ("name", "headline", "intro", "about"):
        if not isinstance(config.get(field), str) or not config[field].strip():
            raise ValueError(f"{field} must be a non-empty string")
    limits = {"name": 80, "headline": 120, "intro": 300, "about": 2000}
    for field, limit in limits.items():
        if len(config[field]) > limit:
            raise ValueError(f"{field} is too long (maximum {limit} characters)")
    lines = config.get("animated_lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 5 or any(not isinstance(x, str) or not x.strip() or len(x) > 60 for x in lines):
        raise ValueError("animated_lines must contain 1–5 non-empty strings, each at most 60 characters")
    if any(estimated_width(line, 20) > 780 for line in lines):
        raise ValueError("An animated line is too wide for the typing banner; shorten it")
    technologies = config.get("technologies", [])
    if not isinstance(technologies, list) or len(technologies) > 20 or any(not isinstance(x, str) or not x.strip() or len(x) > 32 for x in technologies):
        raise ValueError("technologies must be a list of up to 20 labels, each at most 32 characters")
    socials = config.get("socials", [])
    if not isinstance(socials, list) or len(socials) > 8:
        raise ValueError("socials must be a list of up to 8 links")
    for index, social in enumerate(socials, 1):
        if not isinstance(social, dict) or not isinstance(social.get("label"), str) or not social["label"].strip() or len(social["label"]) > 24:
            raise ValueError(f"socials[{index}] must contain a label of 1–24 characters and a URL")
        social["url"] = checked_url(social.get("url"), f"socials[{index}].url")

    projects = config.get("projects")
    if not isinstance(projects, list) or not 1 <= len(projects) <= 8:
        raise ValueError("projects must contain between 1 and 8 project objects")
    seen_slugs: set[str] = set()
    for index, project in enumerate(projects, 1):
        if not isinstance(project, dict):
            raise ValueError(f"projects[{index}] must be an object")
        for field in ("title", "eyebrow", "description", "url"):
            if not isinstance(project.get(field), str) or not project[field].strip():
                raise ValueError(f"projects[{index}].{field} must be a non-empty string")
        if len(project["title"]) > 36:
            raise ValueError(f"projects[{index}].title is too long (maximum 36 characters)")
        if len(project["eyebrow"]) > 28:
            raise ValueError(f"projects[{index}].eyebrow is too long (maximum 28 characters)")
        if len(project["description"]) > 160:
            raise ValueError(f"projects[{index}].description is too long (maximum 160 characters)")
        tags = project.get("tags")
        if not isinstance(tags, list) or not 1 <= len(tags) <= 3 or any(not isinstance(tag, str) or not tag.strip() or len(tag) > 14 for tag in tags):
            raise ValueError(f"projects[{index}].tags must contain 1–3 labels, each at most 14 characters")
        tags_width = sum(math.ceil(estimated_width(tag, 14) + 24) for tag in tags) + 10 * (len(tags) - 1)
        if tags_width > 484:
            raise ValueError(f"projects[{index}].tags are too wide to fit the card; shorten them")
        project["url"] = checked_url(project["url"], f"projects[{index}].url")
        icon = project.get("icon", "code")
        if icon not in {"code", "cube", "map", "terminal"}:
            raise ValueError(f"projects[{index}].icon must be code, cube, map, or terminal")
        project["icon"] = icon
        file_slug = slug(project["title"]) or f"project-{index}"
        if file_slug in seen_slugs:
            raise ValueError(f"projects[{index}].title creates a duplicate SVG filename")
        seen_slugs.add(file_slug)

    colors = config.get("colors", {})
    if not isinstance(colors, dict):
        raise ValueError("colors must be an object")
    for theme in ("dark", "light"):
        palette = colors.get(theme, {})
        if not isinstance(palette, dict):
            raise ValueError(f"colors.{theme} must be an object")
        for key, default in DEFAULT_COLORS[theme].items():
            color = palette.get(key, default)
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ValueError(f"colors.{theme}.{key} must be a six-digit hex color")
    branding = config.get("branding", {})
    if not isinstance(branding, dict):
        raise ValueError("branding must be an object")
    if branding.get("attribution_url"):
        branding["attribution_url"] = checked_url(branding["attribution_url"], "branding.attribution_url")
    mark_path = branding.get("mark_path")
    if mark_path is not None and (not isinstance(mark_path, str) or not mark_path.strip()):
        raise ValueError("branding.mark_path must be null or a relative SVG/PNG path")
    mark_enabled = branding.get("enabled", mark_path is not None)
    if not isinstance(mark_enabled, bool):
        raise ValueError("branding.enabled must be a boolean")
    if mark_enabled and mark_path is None:
        raise ValueError("branding.mark_path is required when branding.enabled is true")
    return config


def estimated_width(text: str, font_size: float) -> float:
    """Conservative width estimate for the generated system-font stack."""
    units = 0.0
    for char in text:
        if char in " il.,'!:;|`":
            units += 0.30
        elif char in "MW@%&QO":
            units += 0.88
        elif char.isupper() or char.isdigit():
            units += 0.66
        elif ord(char) > 0x2E80:
            units += 1.0
        else:
            units += 0.54
    return units * font_size


def wrap_lines(text: str, width: float, font_size: int, max_lines: int) -> list[str]:
    """Greedy word wrap with a width bound; long words can wrap at characters."""
    words = text.strip().split()
    lines: list[str] = []
    current = ""
    for word in words:
        parts = [word]
        if estimated_width(word, font_size) > width:
            parts = []
            chunk = ""
            for char in word:
                if chunk and estimated_width(chunk + char, font_size) > width:
                    parts.append(chunk)
                    chunk = char
                else:
                    chunk += char
            if chunk:
                parts.append(chunk)
        for part in parts:
            candidate = f"{current} {part}".strip()
            if current and estimated_width(candidate, font_size) > width:
                lines.append(current)
                current = part
            else:
                current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        raise ValueError("Text does not fit on the card; shorten it so it wraps to no more than two lines")
    return lines


def resolve_mark_path(config_path: Path, config: dict) -> Path | None:
    branding = config.get("branding", {})
    configured = branding.get("mark_path")
    if not branding.get("enabled", configured is not None):
        return None
    if not configured:
        return None
    raw_path = Path(configured)
    windows_path = PureWindowsPath(configured)
    if raw_path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
        raise ValueError("branding.mark_path must be relative to profile.json; absolute paths are not allowed")
    base = config_path.resolve().parent
    mark_path = (base / raw_path).resolve()
    try:
        mark_path.relative_to(base)
    except ValueError as error:
        raise ValueError("branding.mark_path must stay inside the directory containing profile.json") from error
    if not mark_path.is_file() or mark_path.suffix.lower() not in {".svg", ".png"}:
        raise ValueError("branding.mark_path must point to an existing SVG or PNG file")
    if mark_path.stat().st_size > 512_000:
        raise ValueError("The brand mark must be 500 KB or smaller")
    if mark_path.suffix.lower() == ".png" and not mark_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("branding.mark_path does not contain a valid PNG file")
    if mark_path.suffix.lower() == ".svg":
        sanitize_svg_mark(mark_path.read_bytes())
    return mark_path


def sanitize_svg_mark(raw: bytes) -> ET.Element:
    """Accept a small, self-contained SVG subset and reject active/external content."""
    root = ET.fromstring(raw)
    if root.tag not in {"svg", f"{{{SVG_NS}}}svg"}:
        raise ValueError("The brand mark root element must be <svg>")
    view_box = root.attrib.get("viewBox", "0 0 100 100")
    try:
        values = [float(part) for part in re.split(r"[ ,]+", view_box.strip())]
    except ValueError as error:
        raise ValueError("The brand mark has an invalid viewBox") from error
    if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
        raise ValueError("The brand mark viewBox must contain four numbers and positive dimensions")

    def clean(node: ET.Element) -> ET.Element:
        tag = node.tag.split("}")[-1]
        if node.tag.startswith("{") and not node.tag.startswith(f"{{{SVG_NS}}}"):
            raise ValueError("The brand mark may only use the standard SVG namespace")
        if tag not in SVG_TAGS or tag == "svg" and node is not root:
            raise ValueError(f"The brand mark contains unsupported SVG element <{tag}>")
        clean_node = ET.Element(f"{{{SVG_NS}}}{tag}")
        for raw_name, value in node.attrib.items():
            name = raw_name.split("}")[-1]
            if name not in SVG_ATTRS:
                raise ValueError(f"The brand mark contains unsupported SVG attribute {name!r}")
            if re.search(r"url\s*\(", value, re.IGNORECASE) and not re.fullmatch(r"url\(#[A-Za-z_][\w.-]*\)", value, re.IGNORECASE):
                raise ValueError("The brand mark may only use local SVG references")
            if "javascript:" in value.lower() or "data:" in value.lower() or any(ord(char) < 32 for char in value):
                raise ValueError("The brand mark contains unsafe content")
            clean_node.set(name, value)
        if node.text and node.text.strip():
            raise ValueError("Text nodes are not supported in the brand mark SVG; convert text to paths")
        for child in node:
            clean_node.append(clean(child))
        return clean_node

    clean_root = clean(root)
    clean_root.set("viewBox", view_box)
    return clean_root


def mark_markup(mark_path: Path | None, x: int, y: int, size: int, color: str, opacity: float = 0.25) -> str:
    if mark_path is None:
        return ""
    if mark_path.suffix.lower() == ".png":
        data = base64.b64encode(mark_path.read_bytes()).decode("ascii")
        return f'<image x="{x}" y="{y}" width="{size}" height="{size}" opacity="{opacity:.2f}" href="data:image/png;base64,{data}" aria-hidden="true"/>'
    root = sanitize_svg_mark(mark_path.read_bytes())
    root.set("x", str(x))
    root.set("y", str(y))
    root.set("width", str(size))
    root.set("height", str(size))
    root.set("opacity", f"{opacity:.2f}")
    for node in root.iter():
        for attribute in ("fill", "stroke"):
            if attribute in node.attrib and node.attrib[attribute].lower() not in {"none", "transparent"}:
                node.set(attribute, color)
    ET.register_namespace("", SVG_NS)
    markup = ET.tostring(root, encoding="unicode")
    return markup


def icon_markup(name: str, color: str) -> str:
    shapes = {
        "code": '<path d="m52 67-13 14 13 14m32-28 13 14-13 14M74 59 61 102"/>',
        "cube": '<path d="m68 53 22 12v27L68 104 46 92V65zM46 65l22 13 22-13M68 78v26"/>',
        "map": '<path d="m44 62 16-8 17 8 16-8v40l-16 8-17-8-16 8zM60 54v40m17-32v40"/><circle cx="77" cy="70" r="4"/>',
        "terminal": '<rect x="44" y="57" width="49" height="39" rx="6"/><path d="m54 69 9 7-9 7m17 2h12"/>',
    }
    return f'<g fill="none" stroke="{color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">{shapes[name]}</g>'


def svg_card(project: dict, theme: str, palette: dict, mark_path: Path | None) -> str:
    description_lines = wrap_lines(project["description"], width=525, font_size=19, max_lines=2)
    title_lines = wrap_lines(project["title"], width=445, font_size=23, max_lines=2)
    title_size = min(31, int(445 / max(1, max(estimated_width(line, 1) for line in title_lines))))
    title_baselines = [91] if len(title_lines) == 1 else [75, 101]
    title_markup = "".join(f'<text x="127" y="{baseline}" font-size="{title_size}" font-weight="700" fill="{palette["title"]}">{esc(line)}</text>' for line, baseline in zip(title_lines, title_baselines))
    description_markup = "".join(f'<text x="34" y="{154 + 25 * i}" font-size="19" fill="{palette["body"]}">{esc(line)}</text>' for i, line in enumerate(description_lines))
    tag_items = []
    cursor = 36
    for tag in project["tags"]:
        width = math.ceil(estimated_width(tag, 14) + 24)
        tag_items.append(f'<rect x="{cursor}" y="211" width="{width}" height="28" rx="9" fill="{palette["tag_background"]}"/><text x="{cursor + 11}" y="230" font-size="14" fill="{palette["tag_text"]}">{esc(tag)}</text>')
        cursor += width + 10
    mark = mark_markup(mark_path, 578, 24, 35, palette["accent"], opacity=0.25)
    return f'''<svg xmlns="{SVG_NS}" width="640" height="264" viewBox="-10 -4 640 264" role="img" aria-labelledby="title desc">
<title id="title">{esc(project["title"])}</title><desc id="desc">{esc(project["description"])}</desc>
<rect x="1" y="1" width="618" height="254" rx="19" fill="{palette["background"]}" stroke="{palette["border"]}" stroke-width="2"/>
<rect x="26" y="27" width="84" height="89" rx="21" fill="{palette["surface"]}"/>{icon_markup(project["icon"], palette["accent"])}
<g font-family="-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif">
<text x="129" y="49" font-size="12" letter-spacing="1.5" font-weight="700" fill="{palette["eyebrow"]}">{esc(project["eyebrow"].upper())}</text>
{title_markup}{description_markup}{''.join(tag_items)}
<path d="M560 220h22m-9-9 9 9-9 9" fill="none" stroke="{palette["accent"]}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>{mark}
</g></svg>'''


def typing_url(lines: list[str], color: str) -> str:
    params = {
        "font": "Inter", "weight": "500", "size": "20", "duration": "3000", "pause": "1600",
        "center": "true", "vCenter": "true", "repeat": "true", "width": "820", "height": "48",
        "lines": ";".join(lines), "color": color[1:],
    }
    return "https://readme-typing-svg.demolab.com/?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def profile_assets(config: dict, mark_path: Path | None, asset_prefix: str = ASSET_PREFIX) -> dict[str, str]:
    files: dict[str, str] = {}
    for index, project in enumerate(config["projects"], 1):
        stem = slug(project["title"]) or f"project-{index}"
        for theme in ("light", "dark"):
            palette = {**DEFAULT_COLORS[theme], **config.get("colors", {}).get(theme, {})}
            files[f"projects/{stem}-{theme}.svg"] = svg_card(project, theme, palette, mark_path)
    return files


def render_project_rows(config: dict, forced_theme: str | None = None, asset_prefix: str = ASSET_PREFIX) -> str:
    cards: list[str] = []
    for index, project in enumerate(config["projects"], 1):
        stem = slug(project["title"]) or f"project-{index}"
        light = f"{asset_prefix}/projects/{stem}-light.svg"
        dark = f"{asset_prefix}/projects/{stem}-dark.svg"
        alt = esc(f'{project["title"]}: {project["description"]}')
        if forced_theme:
            image = light if forced_theme == "light" else dark
            card = f'<a href="{esc(project["url"])}"><img src="{image}" width="640" alt="{alt}"/></a>'
        else:
            card = f'<a href="{esc(project["url"])}"><picture><source media="(prefers-color-scheme: dark)" srcset="{dark}"/><source media="(prefers-color-scheme: light)" srcset="{light}"/><img src="{light}" width="640" alt="{alt}"/></picture></a>'
        cards.append(f'<p align="center">{card}</p>')
    return "\n".join(cards)


def render_cards_only(config: dict, asset_prefix: str = ASSET_PREFIX) -> str:
    rows = render_project_rows(config, asset_prefix=asset_prefix)
    return f"{CARDS_START}\n{rows}\n{CARDS_END}\n"


def render_readme(config: dict, forced_theme: str | None = None, asset_prefix: str = ASSET_PREFIX) -> str:
    rows = render_project_rows(config, forced_theme=forced_theme, asset_prefix=asset_prefix)
    socials = " &nbsp;·&nbsp; ".join(f'<a href="{esc(item["url"])}">{esc(item["label"])}</a>' for item in config.get("socials", []))
    colors = {
        theme: {**DEFAULT_COLORS[theme], **config.get("colors", {}).get(theme, {})}
        for theme in ("light", "dark")
    }
    dark_typing = esc(typing_url(config["animated_lines"], colors["dark"]["accent"]))
    light_typing = esc(typing_url(config["animated_lines"], colors["light"]["accent"]))
    if forced_theme:
        typing = light_typing if forced_theme == "light" else dark_typing
        animation_alt = esc(" · ".join(config["animated_lines"]))
        animation_block = f'<p align="center"><img src="{typing}" alt="{animation_alt}"/></p>'
    else:
        animation_alt = esc(" · ".join(config["animated_lines"]))
        animation_block = f'''<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="{dark_typing}"/>
    <source media="(prefers-color-scheme: light)" srcset="{light_typing}"/>
    <img src="{light_typing}" alt="{animation_alt}"/>
  </picture>
</p>'''
    social_block = f"\n<p align=\"center\">{socials}</p>\n" if socials else ""
    technologies = " · ".join(esc(item) for item in config.get("technologies", []))
    tech_block = f"\n## Technologies\n\n{technologies}\n" if technologies else ""
    attrib_url = urllib.parse.quote(config.get("branding", {}).get("attribution_url", TEMPLATE_URL), safe=":/?#[]@!$&'()*+,;=%")
    return f'''{START}
<h1 align="center">{esc(config["name"])}</h1>

<p align="center"><strong>{esc(config["headline"])}</strong></p>
<p align="center">{esc(config["intro"])}</p>

{animation_block}
{social_block}
---

## About

{esc(config["about"].strip()).replace(chr(10), "<br/>")}

## Featured projects

{rows}
{tech_block}
---

*Made with [Modern GitHub Profile README](<{attrib_url}>) · Card layout adapted from [itsCarlosDev/itsCarlosDev](<{SOURCE_URL}>).*
{END}
'''


def write_utf8(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def replace_marked_section(
    existing: str,
    generated: str,
    append: bool,
    start_marker: str = START,
    end_marker: str = END,
) -> tuple[str, str]:
    start_count, end_count = existing.count(start_marker), existing.count(end_marker)
    if start_count != end_count or start_count > 1:
        raise ValueError("README has missing or duplicate template markers; no files were changed")
    if start_count == 1:
        start, end = existing.index(start_marker), existing.index(end_marker)
        if start > end:
            raise ValueError("README template markers are reversed; no files were changed")
        return existing[:start] + generated.rstrip() + existing[end + len(end_marker):], "replace the marked section"
    if not append:
        raise ValueError("README already exists without template markers. No files were changed. Review it, then rerun with --install --cards-only to add only the project cards.")
    prefix = existing.rstrip() + "\n\n" if existing.strip() else ""
    return prefix + generated, "append a marked section while keeping all existing content"


def remove_presentation_block(existing: str) -> str:
    start_count, end_count = existing.count(PRESENTATION_START), existing.count(PRESENTATION_END)
    if start_count != end_count or start_count > 1:
        raise ValueError("README has missing or duplicate template-presentation markers; no files were changed")
    if not start_count:
        return existing
    start, end = existing.index(PRESENTATION_START), existing.index(PRESENTATION_END)
    if start > end:
        raise ValueError("README template-presentation markers are reversed; no files were changed")
    block_end = end + len(PRESENTATION_END)
    return existing[:start].rstrip() + existing[block_end:].lstrip("\r\n")


def backup_path(path: Path) -> Path:
    base = path.with_name(path.name + ".profile-readme-cards.bak")
    candidate = base
    number = 2
    while candidate.exists() or candidate.is_symlink():
        candidate = path.with_name(path.name + f".profile-readme-cards-{number}.bak")
        number += 1
    shutil.copy2(path, candidate)
    return candidate


def checked_directory(path: Path) -> None:
    # Reject symlinks (including dangling ones) and directory redirects/junctions.
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"Refusing to write through redirected directory: {path}")
    if path.exists() and not path.is_dir():
        raise ValueError(f"Expected a directory: {path}")


def safe_asset_directory(target_dir: Path, has_markers: bool) -> Path:
    asset_dir = target_dir / ASSET_PREFIX
    checked_directory(asset_dir.parent)
    checked_directory(asset_dir)
    if asset_dir.exists():
        marker = asset_dir / MANIFEST
        if marker.is_symlink():
            raise ValueError("The generated asset manifest is a symlink")
        if not marker.is_file() and any(asset_dir.iterdir()):
            raise ValueError("The generated asset directory already contains unowned files; move them before installing")
        if marker.is_file() and not has_markers:
            raise ValueError("Generated card assets already exist but README has no template markers; refusing to mix installations")
        checked_directory(asset_dir / "projects")
    return asset_dir


def plan_profile_assets(asset_dir: Path, files: dict[str, str]) -> set[str]:
    """Preflight every reserved asset before backing up, deleting or writing anything."""
    checked_directory(asset_dir.parent)
    checked_directory(asset_dir)
    projects_dir = asset_dir / "projects"
    checked_directory(projects_dir)
    manifest_path = asset_dir / MANIFEST
    if manifest_path.is_symlink() or (manifest_path.exists() and not manifest_path.is_file()):
        raise ValueError("The generated asset manifest is not a regular file")
    previous: set[str] = set()
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            entries = manifest["files"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
            raise ValueError("Generated asset manifest is invalid; no assets were changed") from error
        if not isinstance(entries, list) or any(
            not isinstance(item, str) or not re.fullmatch(r"projects/[a-z0-9_-]+-(?:light|dark)\.svg", item)
            for item in entries
        ) or len(set(entries)) != len(entries):
            raise ValueError("Generated asset manifest contains invalid or unsafe paths; no assets were changed")
        previous = set(entries)

    if asset_dir.exists():
        for path in asset_dir.iterdir():
            if path.name not in {MANIFEST, "projects"}:
                raise ValueError(f"The generated asset directory contains unowned files: {path.name}")
    if projects_dir.exists():
        for path in projects_dir.iterdir():
            relative = f"projects/{path.name}"
            if relative not in previous:
                raise ValueError(f"The generated asset directory contains unowned files: {relative}")
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Generated asset is not a regular file: {relative}")
    for relative in files:
        path = asset_dir / relative
        if path.is_symlink() or (path.exists() and (relative not in previous or not path.is_file())):
            raise ValueError(f"Refusing to overwrite an unowned or redirected asset: {relative}")
    return previous


def write_profile_assets(asset_dir: Path, files: dict[str, str], previous: set[str]) -> None:
    # All paths and ownership have been checked before any mutations.
    for relative in sorted(previous - files.keys()):
        stale_path = asset_dir / relative
        if stale_path.is_file():
            stale_path.unlink()
    for relative, content in files.items():
        write_utf8(asset_dir / relative, content)
    write_utf8(asset_dir / MANIFEST, json.dumps({"files": sorted(files)}, indent=2) + "\n")


def install_profile(config: dict, mark_path: Path | None, target_dir: Path, cards_only: bool, assume_yes: bool) -> str:
    target_dir = target_dir.resolve()
    readme_path = target_dir / "README.md"
    if readme_path.is_symlink():
        raise ValueError("README.md is a symlink; refusing to follow it")
    readme_path.parent.mkdir(parents=True, exist_ok=True)
    exists = readme_path.exists()
    existing = readme_path.read_text(encoding="utf-8") if exists else ""
    has_full_markers = START in existing and END in existing
    has_cards_markers = CARDS_START in existing and CARDS_END in existing
    if cards_only:
        if START in existing or END in existing:
            raise ValueError("README already has a complete managed profile; cards-only installation would duplicate its project cards")
        generated = render_cards_only(config)
        updated, action = replace_marked_section(
            existing,
            generated,
            append=True,
            start_marker=CARDS_START,
            end_marker=CARDS_END,
        )
    else:
        existing = remove_presentation_block(existing)
        generated = render_readme(config)
        updated, action = replace_marked_section(existing, generated, append=False) if exists else (generated, "create a new profile README")
    has_managed_markers = has_full_markers or has_cards_markers
    asset_dir = safe_asset_directory(target_dir, has_managed_markers)
    files = profile_assets(config, mark_path)
    previous = plan_profile_assets(asset_dir, files)
    if exists:
        print(f"WARNING: {action} in {readme_path}. The current README will be backed up before writing.")
        if not assume_yes:
            if not sys.stdin.isatty():
                raise ValueError("Interactive confirmation is unavailable; inspect the target and rerun with --yes")
            if input("Continue? [y/N] ").strip().lower() not in {"y", "yes"}:
                raise ValueError("Cancelled; no files were changed")
        backup = backup_path(readme_path)
        print(f"Backup: {backup.name}")
    write_profile_assets(asset_dir, files, previous)
    write_utf8(readme_path, updated)
    return f"Installed profile README and {len(files)} cards in {target_dir}"


def generate_bundle(config: dict, mark_path: Path | None, output_dir: Path, theme_previews: bool, assume_yes: bool) -> str:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    readme_path = output_dir / "README.md"
    files = profile_assets(config, mark_path)
    output_paths = [readme_path]
    if theme_previews:
        output_paths.extend([output_dir / "README.light.md", output_dir / "README.dark.md"])
    existing_outputs = [path for path in output_paths if path.exists()]
    if any(path.is_symlink() for path in output_paths):
        raise ValueError("A generated output path is a symlink; refusing to follow it")
    if existing_outputs and not assume_yes:
        raise ValueError(f"Output already exists ({', '.join(path.name for path in existing_outputs)}); use --yes to confirm overwriting this generated bundle")
    asset_dir = safe_asset_directory(output_dir, has_markers=True)
    previous = plan_profile_assets(asset_dir, files)
    if existing_outputs:
        print(f"WARNING: replacing generated output files in {output_dir}; previous files will be backed up.")
        for path in existing_outputs:
            if path.is_symlink():
                raise ValueError(f"Refusing to overwrite a symlink: {path.name}")
            print(f"Backup: {backup_path(path).name}")
    write_profile_assets(asset_dir, files, previous)
    write_utf8(readme_path, render_readme(config))
    if theme_previews:
        write_utf8(output_dir / "README.light.md", render_readme(config, forced_theme="light"))
        write_utf8(output_dir / "README.dark.md", render_readme(config, forced_theme="dark"))
    return f"Generated {readme_path} and {len(files)} light/dark project cards."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "profile.json", help="JSON profile config (default: profile.json)")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist", help="safe bundle output folder (default: dist)")
    parser.add_argument("--theme-previews", action="store_true", help="also write full README.light.md and README.dark.md previews")
    parser.add_argument("--install", action="store_true", help="install/update a managed section in target-dir/README.md")
    parser.add_argument("--target-dir", type=Path, default=Path.cwd(), help="profile repository to update with --install (default: current directory)")
    parser.add_argument("--cards-only", "--append", dest="cards_only", action="store_true", help="install/update only project card rows in an existing README (--append is a legacy alias)")
    parser.add_argument("--yes", action="store_true", help="confirm the announced README update")
    args = parser.parse_args()
    if args.cards_only and not args.install:
        parser.error("--cards-only/--append requires --install")
    try:
        config_path = args.config.resolve()
        config = validate_config(json.loads(config_path.read_text(encoding="utf-8")))
        mark_path = resolve_mark_path(config_path, config)
        if args.install:
            print(install_profile(config, mark_path, args.target_dir, args.cards_only, args.yes))
        else:
            print(generate_bundle(config, mark_path, args.output_dir, args.theme_previews, args.yes))
    except (OSError, json.JSONDecodeError, ET.ParseError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
