#!/usr/bin/env python3
"""Verify previews, safe generation, new profiles, and existing README integration."""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import generate


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / generate.ASSET_PREFIX
PREVIEW = ROOT / "examples" / "preview"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def markdown_headings(readme: str) -> list[tuple[str, str]]:
    return re.findall(r"(?m)^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", readme)


class HtmlAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.images: list[str] = []
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.links.append(values["href"] or "")
        if tag == "img" and values.get("src"):
            self.images.append(values["src"] or "")
        if tag == "source" and values.get("srcset"):
            self.sources.append(values["srcset"] or "")


class WorkspaceTemporaryDirectory:
    """Use a regular workspace directory so Windows sandbox ACLs stay inherited."""

    def __init__(self) -> None:
        self.path = ROOT / "verification-work"

    def __enter__(self) -> str:
        if self.path.exists():
            raise RuntimeError("verification-work already exists; move or inspect it before running verification")
        self.path.mkdir()
        return str(self.path)

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        shutil.rmtree(self.path)


def run_generator(*arguments: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(cwd / "generate.py"), *arguments], cwd=cwd, text=True, capture_output=True, check=False)


def verify_repository_preview(config: dict) -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    generated = generate.render_readme(config)
    require(generate.remove_presentation_block(readme) == generated, "Root README profile is stale relative to profile.json")
    require((PREVIEW / "README.md").read_text(encoding="utf-8") == generated, "Adaptive preview differs from the generated profile")
    require(generate.START in readme and generate.END in readme, "Root README must contain the managed profile block")
    require(generate.PRESENTATION_START in readme and generate.PRESENTATION_END in readme, "Root README must link visitors to template setup instructions")
    require("TEMPLATE.md" in readme and "public upstream projects" in readme, "Root demo must explain its sample content and link to setup instructions")
    require('width="49.8%"' not in generated, "Project cards must not be forced into two narrow columns")
    featured = re.search(r"## Featured projects\n\n(.*?)(?:\n## Technologies|\n---)", generated, re.DOTALL)
    require(featured is not None, "Generated profile must include the project section")
    project_rows = re.findall(r'<p align="center">.*?</p>', featured.group(1))
    require(len(project_rows) == len(config["projects"]), "Each project card must have its own centered row")
    require(all(row.count("<picture>") == 1 and 'width="640"' in row for row in project_rows), "Each project row must display one responsive 640px card")
    template_url = config["branding"]["attribution_url"]
    require(f"[Modern GitHub Profile README](<{template_url}>)" in generated, "Template attribution destination or label is wrong")
    require(f"[itsCarlosDev/itsCarlosDev](<{generate.SOURCE_URL}>)" in generated, "Original card-layout authorship credit is missing")
    unconfigured_brand = json.loads(json.dumps(config))
    unconfigured_brand["branding"].pop("attribution_url", None)
    require(f"[Modern GitHub Profile README](<{generate.TEMPLATE_URL}>)" in generate.render_readme(unconfigured_brand), "Default template attribution URL is wrong")
    parser = HtmlAudit()
    parser.feed(readme)
    expected_projects = {project["url"] for project in config["projects"]}
    require(expected_projects.issubset(set(parser.links)), "A project card link is missing from the root profile")
    require(len(parser.images) == len(config["projects"]) + 1, "Root profile must include the animation and all project cards")
    for image in parser.images:
        if image.startswith("https://"):
            continue
        require((ROOT / image).is_file(), f"Missing template-distributed image: {image}")
        require(not Path(image).is_absolute(), f"Absolute image path in README: {image}")
    local_sources = [source for source in parser.sources if not source.startswith("https://")]
    require(len(local_sources) == len(config["projects"]) * 2, "Adaptive README must contain light and dark sources for every project")
    for source in local_sources:
        require((ROOT / source).is_file(), f"Missing adaptive theme card: {source}")
    credit_line = next(line for line in generated.splitlines() if "[Modern GitHub Profile README]" in line)
    require("<svg" not in credit_line and not re.search(r"\.svg(?:[)>\s]|$)", credit_line), "Attribution must be a visible Markdown link, independent of card SVGs")

    for theme, suffix in (("light", "-light.svg"), ("dark", "-dark.svg")):
        preview = (PREVIEW / f"README.{theme}.md").read_text(encoding="utf-8")
        require("prefers-color-scheme" not in preview, f"{theme} preview must fix both the cards and banner to one theme")
        preview_parser = HtmlAudit()
        preview_parser.feed(preview)
        card_images = [src for src in preview_parser.images if src.endswith(("-light.svg", "-dark.svg"))]
        require(len(card_images) == len(config["projects"]), f"{theme} full preview does not contain every card")
        require(all(src.endswith(suffix) for src in card_images), f"{theme} preview mixes light and dark cards")
        for src in card_images:
            require((PREVIEW / src).is_file(), f"Missing {theme} preview card: {src}")


def verify_screenshots() -> int:
    expected = {
        "cards-layout-light.png": (640, 1104),
        "cards-layout-dark.png": (640, 1104),
        "profile-cards-mobile-light.png": (360, 621),
        "profile-cards-mobile-dark.png": (360, 621),
        "card-width-audit.png": (440, 753),
    }
    for name, dimensions in expected.items():
        path = ROOT / "examples" / "screenshots" / name
        data = path.read_bytes()
        require(len(data) > 1000 and data.startswith(b"\x89PNG\r\n\x1a\n"), f"Missing or empty rendered PNG: {name}")
        actual = struct.unpack(">II", data[16:24])
        require(actual == dimensions, f"Unexpected rendered screenshot dimensions for {name}: {actual}")
    return len(expected)


def verify_cards(config: dict) -> int:
    card_files = list(ASSETS.rglob("*.svg"))
    require(len(card_files) == len(config["projects"]) * 2, "Template repository must include every generated light/dark card")
    require((ASSETS / generate.MANIFEST).is_file(), "Generated assets need an ownership manifest")
    require(config["branding"].get("enabled") is False, "The original triangle watermark must be disabled by default")
    enabled_brand = json.loads(json.dumps(config))
    enabled_brand["branding"]["enabled"] = True
    mark_path = generate.resolve_mark_path(ROOT / "profile.json", enabled_brand)
    require(mark_path is not None and mark_path.name == "infinite-triangle.svg", "The original triangle SVG must remain available as an option")
    no_mark = json.loads(json.dumps(config))
    require(generate.resolve_mark_path(ROOT / "profile.json", no_mark) is None, "branding.enabled=false must disable the watermark")
    default_mark_path = generate.resolve_mark_path(ROOT / "profile.json", config)
    require(default_mark_path is None, "Default generated cards must not contain the watermark")
    sample_project = config["projects"][0]
    light_marked = generate.svg_card(sample_project, "light", {**generate.DEFAULT_COLORS["light"], **config["colors"]["light"]}, mark_path)
    dark_marked = generate.svg_card(sample_project, "dark", {**generate.DEFAULT_COLORS["dark"], **config["colors"]["dark"]}, mark_path)
    require('x="578"' in light_marked and 'y="24"' in light_marked and 'width="35"' in light_marked and 'height="35"' in light_marked and 'opacity="0.25"' in light_marked, "Watermark size, position, or opacity changed")
    require(578 >= 129 + 445 and 24 + 35 <= 75 and 578 + 35 <= 619, "Watermark must remain clear of project titles and inside the card border")
    require(35 * 320 / 640 >= 17 and 0.25 * 100 >= 24, "Watermark must remain legible at a 320px card width")
    require('fill="#148B8E"' in light_marked and 'fill="#55C7BE"' in dark_marked, "Watermark tint must follow each theme accent")
    disabled_card = generate.svg_card(sample_project, "light", {**generate.DEFAULT_COLORS["light"], **config["colors"]["light"]}, None)
    disabled_config_card = generate.svg_card(sample_project, "light", {**generate.DEFAULT_COLORS["light"], **config["colors"]["light"]}, generate.resolve_mark_path(ROOT / "profile.json", no_mark))
    require(disabled_card == disabled_config_card and disabled_card.count("<svg ") == 1, "Disabled watermark must not be emitted")
    for project in config["projects"]:
        stem = generate.slug(project["title"]) or "project"
        for theme in ("light", "dark"):
            path = ASSETS / "projects" / f"{stem}-{theme}.svg"
            require(path.is_file(), f"Missing distributed project card: {path.name}")
            root = ET.fromstring(path.read_text(encoding="utf-8"))
            palette = {**generate.DEFAULT_COLORS[theme], **config.get("colors", {}).get(theme, {})}
            expected_markup = generate.svg_card(project, theme, palette, default_mark_path)
            require(path.read_text(encoding="utf-8") == expected_markup, f"Distributed card is stale relative to profile.json: {path.name}")
            require(root.attrib.get("width") == "640" and root.attrib.get("height") == "264", f"Incorrect intrinsic card size: {path.name}")
            require(root.attrib.get("viewBox") == "-10 -4 640 264", f"Incorrect card viewBox: {path.name}")
            texts = [node for node in root.iter() if node.tag.endswith("text")]
            for node in texts:
                value = "".join(node.itertext())
                font = float(node.attrib.get("font-size", "14"))
                baseline = int(float(node.attrib.get("y", "0")))
                if baseline in {75, 91, 101}:
                    require(generate.estimated_width(value, font) <= 445, f"Title text may exceed the card at 640 px: {path.name}: {value}")
                elif baseline in {154, 179}:
                    require(generate.estimated_width(value, font) <= 525, f"Description may exceed the card at 640 px: {path.name}: {value}")
            # SVG scaling is proportional; check each requested actual CSS width.
            for display_width in (160, 180, 240, 320, 440, 640):
                scale = display_width / 640
                for node in texts:
                    value = "".join(node.itertext())
                    font = float(node.attrib.get("font-size", "14"))
                    x = float(node.attrib.get("x", "0"))
                    right = (x + generate.estimated_width(value, font)) * scale
                    require(right <= 580 * scale, f"Text bound failed at {display_width}px in {path.name}: {value}")
    return len(card_files)


def verify_security_and_determinism(config: dict) -> None:
    special = json.loads(json.dumps(config))
    special["name"] = 'Jules "Q" <dev & maps>'
    special["headline"] = 'R&D "systems" <geo>'
    special["intro"] = 'C++ & Python <safe> "quotes"'
    special["about"] = 'Plain <about> & symbols\nSecond line with 東京 and café.'
    special["animated_lines"] = ['Two < three & "four"', "Unicode: café · Ω · 東京"]
    special["socials"] = [{"label": "Code & notes", "url": "https://example.com/?q=maps%26data"}]
    special["technologies"] = ["C++", "R&D", "Ω"]
    special["colors"]["light"]["accent"] = "#12AB34"
    special["colors"]["dark"]["accent"] = "#E36721"
    special["projects"] = [
        {"title": 'R&D "Maps" <V2>', "eyebrow": "OPEN & CLEAR", "description": 'Long copy with <angles>, "quotes", C++, café, naïve, Ω, and 東京 that still wraps cleanly in the card.', "tags": ["C++", "R&D", "v2.0"], "url": "https://example.com/project?view=map%26data", "icon": "map"},
        {"title": "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW", "eyebrow": "LONG TITLE", "description": "A second project checks its stacked row and a very wide title.", "tags": ["C", "Maps"], "url": "https://example.com/long-title", "icon": "code"},
    ]
    generate.validate_config(special)
    readme1 = generate.render_readme(special)
    readme2 = generate.render_readme(special)
    require(readme1 == readme2, "README generation must be deterministic")
    require("&lt;dev &amp; maps&gt;" in readme1 and "&lt;about&gt; &amp; symbols" in readme1, "User strings must be escaped in generated markup")
    require("&amp;weight=" in readme1 and "&quot;four&quot;" in readme1, "Animation URLs and text attributes must be escaped")
    require("color=12AB34" in readme1 and "color=E36721" in readme1, "Animated header must use customized light/dark accent colors")
    require(f"[Modern GitHub Profile README](<{generate.TEMPLATE_URL}>)" in readme1, "Template attribution must link to the template repository")
    require(f"[itsCarlosDev/itsCarlosDev](<{generate.SOURCE_URL}>)" in readme1, "Original design authorship credit must remain visible")
    for theme, accent in (("light", "#12AB34"), ("dark", "#E36721")):
        palette = {**generate.DEFAULT_COLORS[theme], **special["colors"][theme]}
        require(f'stroke="{accent}"' in generate.svg_card(special["projects"][0], theme, palette, None), f"{theme} card must use its configured accent")
    require(str(ROOT) not in readme1, "Generated README must not contain a machine-local absolute path")
    for project in special["projects"]:
        stem = generate.slug(project["title"])
        for theme in ("light", "dark"):
            markup = generate.svg_card(project, theme, generate.DEFAULT_COLORS[theme], None)
            require(str(ROOT) not in markup, "Generated SVG must not contain a machine-local absolute path")
            parsed = ET.fromstring(markup)
            require(parsed.tag.endswith("svg"), "Generated SVG must be parseable XML")
            title_lines = [n for n in parsed.iter() if n.tag.endswith("text") and int(float(n.attrib.get("y", "0"))) in {75, 91, 101}]
            require(1 <= len(title_lines) <= 2, f"Long title did not fit on one or two lines: {project['title']}")
            expected = generate.svg_card(project, theme, generate.DEFAULT_COLORS[theme], None)
            require(markup.encode("utf-8") == expected.encode("utf-8"), f"Nondeterministic SVG serialization for {stem}-{theme}")
    for bad_url in ("javascript:alert(1)", "http://example.com", "https://example.com/a b"):
        candidate = json.loads(json.dumps(config))
        candidate["projects"][0]["url"] = bad_url
        try:
            generate.validate_config(candidate)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Unsafe URL was accepted: {bad_url}")
    for unsafe_svg in (
        b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)" viewBox="0 0 10 10"><path d="M0 0"/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><script>alert(1)</script></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><image href="https://example.com/x"/></svg>',
    ):
        try:
            generate.sanitize_svg_mark(unsafe_svg)
        except ValueError:
            pass
        else:
            raise AssertionError("Unsafe SVG logo input was accepted")
    try:
        generate.resolve_mark_path(ROOT / "profile.json", {"branding": {"mark_path": "../generate.py"}})
    except ValueError:
        pass
    else:
        raise AssertionError("Logo path traversal was accepted")


def verify_install_flows(config: dict) -> None:
    with WorkspaceTemporaryDirectory() as temp_name:
        temp = Path(temp_name)
        bundle = temp / "bundle"
        config_file = temp / "bundle-config.json"
        bundled_mark = temp / config["branding"]["mark_path"]
        bundled_mark.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / config["branding"]["mark_path"], bundled_mark)
        config_file.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        bundle_run = run_generator("--config", str(config_file), "--output-dir", str(bundle), "--theme-previews", cwd=ROOT)
        require(bundle_run.returncode == 0, f"Bundle generation failed: {bundle_run.stderr}")
        initial_bundle = {path.relative_to(bundle).as_posix(): path.read_bytes() for path in bundle.rglob("*") if path.is_file()}
        for relative, content in initial_bundle.items():
            require(str(ROOT).encode("utf-8") not in content and str(ROOT).replace("\\", "/").encode("utf-8") not in content, f"Absolute workspace path leaked into bundle file {relative}")
            require(b"\r\n" not in content, f"Generated bundle does not use deterministic LF line endings: {relative}")
        bundle_readme = (bundle / "README.md").read_text(encoding="utf-8")
        bundle_parser = HtmlAudit()
        bundle_parser.feed(bundle_readme)
        for source in bundle_parser.images:
            if not source.startswith("https://"):
                require((bundle / source).is_file(), f"Bundle README references an omitted generated asset: {source}")
        require((bundle / "README.light.md").is_file() and (bundle / "README.dark.md").is_file(), "Bundle is missing a full theme preview")
        previous_bundle = (bundle / "README.md").read_bytes()
        refused_bundle = run_generator("--config", str(config_file), "--output-dir", str(bundle), "--theme-previews", cwd=ROOT)
        require(refused_bundle.returncode != 0 and "--yes" in refused_bundle.stderr, "Existing bundle must require explicit overwrite confirmation")
        require((bundle / "README.md").read_bytes() == previous_bundle, "Refused bundle overwrite changed README")
        confirmed_bundle = run_generator("--config", str(config_file), "--output-dir", str(bundle), "--theme-previews", "--yes", cwd=ROOT)
        require(confirmed_bundle.returncode == 0, f"Confirmed bundle refresh failed: {confirmed_bundle.stderr}")
        require((bundle / "README.md.profile-readme-cards.bak").read_bytes() == previous_bundle, "Bundle overwrite backup is not exact")
        for relative, content in initial_bundle.items():
            require((bundle / Path(relative)).read_bytes() == content, f"Repeated bundle generation is not deterministic: {relative}")

        new_profile = temp / "same-name-new-profile"
        shutil.copytree(ROOT, new_profile, ignore=shutil.ignore_patterns(".git", "dist", "__pycache__", ".verify-profile-readme-*", "profile-readme-cards-verify-*", "*.profile-readme-cards*.bak", temp.name))
        special_config = json.loads(json.dumps(config))
        special_config["name"] = "Template User"
        special_config["projects"] = [
            {"title": 'R&D "Maps" <V2>', "eyebrow": "PUBLIC DEMO", "description": 'A new same-name repo can regenerate cards without touching SVG source files; includes <angles> & "quotes".', "tags": ["Python", "Maps"], "url": "https://example.com/new-profile", "icon": "map"}
        ]
        (new_profile / "profile.json").write_text(json.dumps(special_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        initial_new_readme = (new_profile / "README.md").read_text(encoding="utf-8")
        result = run_generator("--install", "--yes", cwd=new_profile)
        require(result.returncode == 0, f"New template profile installation failed: {result.stderr}")
        new_readme = (new_profile / "README.md").read_text(encoding="utf-8")
        require("Template User" in new_readme and "CPython" not in new_readme, "New profile did not regenerate from profile.json")
        require(generate.PRESENTATION_START not in new_readme and "TEMPLATE.md" not in new_readme, "Template-only presentation message leaked into the customized profile")
        require((new_profile / generate.ASSET_PREFIX / "projects" / "r-d-maps-v2-light.svg").is_file(), "Generated card is not part of a new profile repository")
        require(len(list((new_profile / generate.ASSET_PREFIX / "projects").glob("*.svg"))) == 2, "Removed demo projects left stale generated cards behind")
        template_backup = new_profile / "README.md.profile-readme-cards.bak"
        require(template_backup.is_file() and template_backup.read_text(encoding="utf-8") == initial_new_readme, "Template README backup is not an exact copy")
        full_profile_before_cards_only = (new_profile / "README.md").read_bytes()
        duplicate_install = run_generator("--target-dir", str(new_profile), "--install", "--cards-only", "--yes", cwd=ROOT)
        require(duplicate_install.returncode != 0 and "complete managed profile" in duplicate_install.stderr, "Cards-only mode must refuse to duplicate the projects in a complete template profile")
        require((new_profile / "README.md").read_bytes() == full_profile_before_cards_only, "Refused cards-only install changed a complete profile README")

        existing = temp / "existing-profile"
        existing.mkdir()
        original = "# Existing profile\n\nKeep my introduction.\n\n![My existing image](assets/my-own.svg)\n\n## Projects\n\nPersonal project section.\n\n## Work\n\nMy existing projects.\n"
        (existing / "README.md").write_text(original, encoding="utf-8", newline="\n")
        existing_image = existing / "assets" / "my-own.svg"
        existing_image.parent.mkdir(parents=True)
        existing_image.write_bytes(b"existing user asset")
        # Invoke the source generator while targeting the separate existing profile repository.
        command = [sys.executable, str(ROOT / "generate.py"), "--config", str(ROOT / "profile.json"), "--target-dir", str(existing), "--install"]
        refused = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=False)
        require(refused.returncode != 0 and "--cards-only" in refused.stderr, "Existing README without markers must be refused without an explicit cards-only install")
        require((existing / "README.md").read_text(encoding="utf-8") == original, "Refused installation changed existing README content")
        require(not (existing / generate.ASSET_PREFIX).exists(), "Refused installation wrote generated assets")
        appended = subprocess.run(command + ["--cards-only", "--yes"], cwd=ROOT, text=True, capture_output=True, check=False)
        require(appended.returncode == 0, f"Existing profile cards-only install failed: {appended.stderr}")
        merged = (existing / "README.md").read_text(encoding="utf-8")
        require(merged.startswith(original.rstrip()), "Existing README's original content was lost")
        require(existing_image.read_bytes() == b"existing user asset", "Existing user asset was changed")
        require(generate.CARDS_START in merged and generate.CARDS_END in merged, "Existing profile did not receive cards-only managed markers")
        require(generate.START not in merged and generate.END not in merged, "Cards-only install must not add full-profile markers")
        require(markdown_headings(merged) == markdown_headings(original), "Cards-only install duplicated or changed existing headings/sections")
        cards_section = merged[merged.index(generate.CARDS_START):merged.index(generate.CARDS_END)]
        require(not re.search(r"(?m)^\s*#{1,6}\s", cards_section), "Cards-only managed section must not add a duplicate heading")
        require("Sample Developer" not in cards_section and "## About" not in cards_section and "## Technologies" not in cards_section, "Cards-only install included full-profile content")
        existing_parser = HtmlAudit()
        existing_parser.feed(cards_section)
        require({project["url"] for project in config["projects"]}.issubset(set(existing_parser.links)), "Cards-only section must contain linked project cards")
        backup = existing / "README.md.profile-readme-cards.bak"
        require(backup.is_file() and backup.read_text(encoding="utf-8") == original, "Existing README backup is not an exact copy")
        before_prefix = merged[:merged.index(generate.CARDS_START)]
        before_suffix = merged[merged.index(generate.CARDS_END) + len(generate.CARDS_END):]
        update = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
        update["name"] = "Updated Existing User"
        update["projects"] = [
            {"title": "Updated Card", "eyebrow": "UPDATED", "description": "Updated card-only project copy.", "tags": ["Python", "New"], "url": "https://example.com/updated-card", "icon": "code"}
        ]
        (temp / "updated.json").write_text(json.dumps(update, indent=2) + "\n", encoding="utf-8", newline="\n")
        rerun = subprocess.run([sys.executable, str(ROOT / "generate.py"), "--config", str(temp / "updated.json"), "--target-dir", str(existing), "--install", "--cards-only", "--yes"], cwd=ROOT, text=True, capture_output=True, check=False)
        require(rerun.returncode == 0, f"Managed block update failed: {rerun.stderr}")
        after = (existing / "README.md").read_text(encoding="utf-8")
        require("Updated Existing User" not in after, "Cards-only update must not add or replace a full-profile identity")
        require("https://example.com/updated-card" in after and "https://example.com/new-profile" not in after, "Cards-only update did not refresh the managed project links")
        require(after.startswith(before_prefix) and after[after.index(generate.CARDS_END) + len(generate.CARDS_END):] == before_suffix, "Content outside the cards-only managed section changed")
        require(markdown_headings(after) == markdown_headings(original), "Cards-only update duplicated or changed existing headings/sections")
        update_backup = existing / "README.md.profile-readme-cards-2.bak"
        require(update_backup.read_text(encoding="utf-8") == merged, "Cards-only updates must back up the prior README")

        legacy_append = temp / "legacy-append"
        legacy_append.mkdir()
        (legacy_append / "README.md").write_text(original, encoding="utf-8", newline="\n")
        legacy = subprocess.run(command + ["--target-dir", str(legacy_append), "--append", "--yes"], cwd=ROOT, text=True, capture_output=True, check=False)
        require(legacy.returncode == 0, f"Legacy --append alias failed: {legacy.stderr}")
        legacy_readme = (legacy_append / "README.md").read_text(encoding="utf-8")
        require(markdown_headings(legacy_readme) == markdown_headings(original), "Legacy --append alias must also add cards only without duplicate headings")
        require(generate.CARDS_START in legacy_readme and generate.START not in legacy_readme, "Legacy --append alias did not use cards-only markers")

        conflicted = temp / "asset-conflict"
        conflicted.mkdir()
        conflict_readme = "# Keep this profile intact\n"
        (conflicted / "README.md").write_text(conflict_readme, encoding="utf-8", newline="\n")
        conflict_asset = conflicted / generate.ASSET_PREFIX / "custom.txt"
        conflict_asset.parent.mkdir(parents=True)
        conflict_asset.write_text("owned by the profile author", encoding="utf-8", newline="\n")
        collision = subprocess.run(command[:command.index("--target-dir")] + ["--target-dir", str(conflicted), "--install", "--cards-only", "--yes"], cwd=ROOT, text=True, capture_output=True, check=False)
        require(collision.returncode != 0 and "unowned files" in collision.stderr, "Unowned generated-asset directory should be refused")
        require((conflicted / "README.md").read_text(encoding="utf-8") == conflict_readme, "Asset collision refusal changed the existing README")


def verify_asset_ownership() -> None:
    with WorkspaceTemporaryDirectory() as temp_name:
        temp = Path(temp_name)
        target = temp / "owned-profile"
        target.mkdir()
        (target / "README.md").write_text("# Existing profile\n", encoding="utf-8")
        args = ("--target-dir", str(target), "--install", "--cards-only", "--yes")
        result = run_generator(*args, cwd=ROOT)
        require(result.returncode == 0, f"Initial cards-only setup failed: {result.stderr}")
        asset_dir = target / generate.ASSET_PREFIX
        manifest = asset_dir / generate.MANIFEST
        original_manifest = manifest.read_bytes()

        def snapshot(directory: Path) -> dict[str, bytes]:
            return {file.relative_to(directory).as_posix(): file.read_bytes()
                    for file in directory.rglob("*") if file.is_file()}

        def must_refuse(arguments: tuple[str, ...], directory: Path, label: str) -> None:
            before = snapshot(directory)
            rejected = run_generator(*arguments, cwd=ROOT)
            require(rejected.returncode != 0, f"{label} should have been rejected")
            require(snapshot(directory) == before, f"{label} changed files or created backups")

        # A manifest is not permission to overwrite or delete arbitrary user files.
        own_file = asset_dir / "projects" / "my-own.svg"
        own_file.write_text("personal artwork", encoding="utf-8")
        must_refuse(args, target, "Unowned asset in a managed directory")
        own_file.unlink()
        manifest.write_text(json.dumps({"files": ["../my-own.svg"]}), encoding="utf-8")
        must_refuse(args, target, "Unsafe manifest entry")
        manifest.write_bytes(original_manifest)

        # A generated filename can collide with an unowned file after a config update.
        manifest_entries = json.loads(original_manifest)
        manifest_entries["files"].remove("projects/cpython-light.svg")
        manifest.write_text(json.dumps(manifest_entries), encoding="utf-8")
        must_refuse(args, target, "Unowned asset with a generated filename")
        manifest.write_bytes(original_manifest)

        bundle = temp / "bundle"
        bundle_args = ("--output-dir", str(bundle), "--theme-previews", "--yes")
        result = run_generator(*bundle_args, cwd=ROOT)
        require(result.returncode == 0, f"Initial bundle setup failed: {result.stderr}")
        (bundle / generate.ASSET_PREFIX / "personal.txt").write_text("keep", encoding="utf-8")
        must_refuse(bundle_args, bundle, "Unowned bundle asset")

        redirected = temp / "redirected-profile"
        redirected.mkdir()
        (redirected / "README.md").write_text("# Redirected\n", encoding="utf-8")
        outside = temp / "outside-assets"
        outside.mkdir()
        try:
            (redirected / "assets").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            print("NOTE: directory symlink test skipped (OS does not grant symlink creation).")
        else:
            outside_before = snapshot(outside)
            must_refuse(("--target-dir", str(redirected), "--install", "--cards-only", "--yes"),
                        redirected, "Redirected assets parent")
            require(snapshot(outside) == outside_before, "Installer wrote through a directory symlink")


def main() -> int:
    config = generate.validate_config(json.loads((ROOT / "profile.json").read_text(encoding="utf-8")))
    verify_repository_preview(config)
    screenshot_count = verify_screenshots()
    card_count = verify_cards(config)
    verify_security_and_determinism(config)
    verify_install_flows(config)
    verify_asset_ownership()
    print("PASS: root demo, template-only installation message, and both visible credits")
    print(f"PASS: adaptive/light/dark previews and {card_count} distributed card assets")
    print(f"PASS: {screenshot_count} non-empty PNG previews have the expected desktop, mobile, and exact-width dimensions")
    print("PASS: 160px, 180px, 240px, 320px, 440px, and 640px vector-bound estimates; long/special text; HTTPS and SVG input safety")
    print("PASS: new full-profile installation; cards-only integration/update, no duplicated headings, backups, and legacy --append alias")
    print("PASS: asset ownership, manifest path validation, redirected directories and conflict preflight")
    print("PASS: custom light/dark accent colors flow into the animated header and cards")
    print("NOTE: these are local structural/layout checks, not a browser or GitHub rendering test.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
