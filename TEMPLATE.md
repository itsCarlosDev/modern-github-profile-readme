# Modern GitHub Profile README

This repository is a GitHub Profile README template. The root `README.md` is a complete visual demo profile; the presentation note above it points here for setup and is removed when the profile is installed. Edit `profile.json` for names, text, links, colors, technologies, and projects. Project card SVGs are generated; do not edit them by hand.

**Suggested repository metadata**

- Name: `modern-github-profile-readme`
- Description: `A reusable GitHub Profile README template with theme-aware SVG project cards and a zero-dependency Python generator.`
- Topics: `github-profile-readme`, `readme-template`, `svg`, `python`, `github-profile`

The template and generator are maintained at [itsCarlosDev/modern-github-profile-readme](https://github.com/itsCarlosDev/modern-github-profile-readme); the card layout is adapted from [itsCarlosDev/itsCarlosDev](https://github.com/itsCarlosDev/itsCarlosDev). The original infinite-triangle logo is included in `assets/branding/`; it is off in generated cards by default and can be enabled optionally. Generated profiles link visibly to the template and retain a separate credit to the original profile.

## Create a new profile

Requirements: Python 3.10 or later and Git. No Python packages need to be installed.

1. From the template repository, choose **Use this template → Create a new repository**. Name it exactly after your GitHub username. Create it **private first**, so the sample profile is not displayed publicly while you personalize it.
2. Clone the new repository to your computer and edit `profile.json`.
3. From the repository root, run:

   **Windows PowerShell:**

   ```powershell
   py -3 generate.py --install
   ```

   **macOS / Linux:**

   ```sh
   python3 generate.py --install
   ```

4. The generator warns that it will update the marked profile section, backs up `README.md`, and asks before changing files. Review the backup and `git diff`. Use `--yes` only after reviewing the target, for example `py -3 generate.py --install --yes`.
5. Push your changes, then change the profile repository to public. GitHub displays the root README when the public repository name matches your username.

The README is already a complete profile before you run the generator. A new same-name repository therefore has a visible layout from its first commit. After you edit `profile.json`, `--install` updates the managed full-profile section, removes the template-only presentation note, and regenerates the cards in the internal `assets/profile-readme-cards/` directory.

## Add the cards to an existing profile

Keep your current profile repository and its README. Clone this template separately, edit its `profile.json`, then point the generator at your existing profile repository:

```powershell
py -3 generate.py --target-dir ..\username\username --install --cards-only
```

```sh
python3 generate.py --target-dir ../username/username --install --cards-only
```

This mode adds only linked project-card rows inside their own hidden markers; it does not add a name, animation, About or Technologies sections, or a heading that could duplicate one in your README. On the first run, the generator warns, creates a backup, and asks before writing. Review the backup and diff. Move the marked card block to the place you want it in your README if needed. Later runs update only that block and back up the README again. Existing content and headings stay in place. `--append` remains available as a legacy alias for `--cards-only`.

Use `--install` without `--cards-only` only for the complete profile flow: a new profile README, or an existing README with this template's full-profile markers. An existing unmarked README is refused by default. The full-profile installer never appends a second profile to it.

Card assets are written only to `assets/profile-readme-cards/`, an internal directory reserved for this generator. If that directory already contains files that it cannot identify as generated, installation stops rather than replacing them. Your other README images and assets are not moved or overwritten.

### Output bundle instead of direct installation

To generate a self-contained bundle without modifying a profile repository, run:

```sh
python3 generate.py --output-dir dist --theme-previews
```

The folder contains `README.md`, both complete fixed-theme previews, and the matching card SVGs. Existing bundle files require the explicit `--yes` option and are backed up first. Copy the generated README and internal `assets/profile-readme-cards/` directory into a profile repository only after reviewing them. For existing profiles, use `--target-dir ... --install --cards-only` to preserve surrounding content and add only the project cards.

## Customize `profile.json`

The sample file demonstrates every field. Replace its sample identity, text, social links, technologies, and public reference projects before making a new profile public. Links must use HTTPS. The sample projects are public upstream repositories and are **not** presented as work by the sample profile owner.

Each project object has a title, eyebrow label, short description, one to three tags, a destination URL, and an optional icon (`code`, `cube`, `map`, or `terminal`). Edit `eyebrow` and `tags` directly in each project entry in `profile.json`: the eyebrow is uppercased on the card (up to 28 characters), and each item in `tags` becomes a chip (one to three chips, up to 14 characters each). Titles up to 36 characters wrap across one or two lines. Descriptions up to 160 characters wrap to two lines; the generator rejects text that cannot fit. The generator also checks that the combined tag labels fit the card.

Example project entry:

```json
{
  "title": "Climate Data Explorer",
  "eyebrow": "OPEN DATA PROJECT",
  "description": "An interactive dashboard that makes regional climate data easier to explore.",
  "tags": ["Python", "Pandas", "Maps"],
  "url": "https://github.com/your-username/climate-data-explorer",
  "icon": "map"
}
```

Names and labels are escaped before being placed in generated HTML/SVG. URLs are restricted to HTTPS. The `about` field is plain text; line breaks are preserved, while HTML is escaped. The optional brand mark must be a relative path beside `profile.json` (or below it), no larger than 500 KB. SVG marks are restricted to a self-contained subset of paths, shapes, and gradients; scripts, event handlers, external images, and absolute paths are rejected. PNG is embedded as data in the card SVG.

### Optional card watermark

`profile.json` includes the original infinite-triangle asset, with `branding.enabled` set to `false` by default. To use it as a card watermark, set this value to `true`. The generator converts its SVG paths to each theme's configured accent color and applies 25% opacity at 35 × 35 px. Keep the separate Markdown template attribution in your profile; it remains visible independently of the card image and watermark setting.

## Preview and verification

- [Adaptive preview](examples/preview/README.md) uses GitHub's light/dark preference switch.
- [Light mode preview](examples/preview/README.light.md)
- [Dark mode preview](examples/preview/README.dark.md)
- [Profile card assets](assets/profile-readme-cards/)

### Rendered card layouts

The cards are listed in one column at their 640 px design width. GitHub scales oversized images to fit narrower content areas, so desktop keeps the full-sized design while mobile avoids squeezing two cards side by side. GitHub's README sanitizer removes inline CSS and classes, so a media-query layout switch cannot be relied on here. The captures below were rasterized from the SVGs with `resvg_py`; they are local previews, not GitHub renders.

**Desktop · light · 640 px design width**

![Desktop profile cards in light mode at their 640px design width](examples/screenshots/cards-layout-light.png)

**Mobile · light · 360 px available width**

![Mobile profile cards in light mode at 360px available width](examples/screenshots/profile-cards-mobile-light.png)

**Desktop · dark · 640 px design width**

![Desktop profile cards in dark mode at their 640px design width](examples/screenshots/cards-layout-dark.png)

**Mobile · dark · 360 px available width**

![Mobile profile cards in dark mode at 360px available width](examples/screenshots/profile-cards-mobile-dark.png)

The width diagnostic renders one card at exactly 160, 180, 240, 320, and 440 CSS pixels. Widths below 320 px are useful for stress testing but too narrow for the secondary labels and chips to read comfortably; use the full column whenever the profile content allows it.

![Single project card rendered at five exact CSS widths for a legibility diagnostic](examples/screenshots/card-width-audit.png)

Run `py -3 verify.py` on Windows or `python3 verify.py` on macOS/Linux. It checks the generated README, Markdown credit, relative image links, card XML, theme palettes, wrapped copy, filenames, and security cases. This is a local structural and layout-bound check; it does not emulate GitHub's image proxy or sanitizer. Review the Markdown in a GitHub preview after uploading to a private profile repository, before making it public.

## Template repository setup

After creating this independent repository on GitHub, set its name, description, and topics to the values above. Open **Settings → General → Template repository** and enable **Template repository**. This is a GitHub setting and is not stored in files. Keep the repository public if you want anyone to use it.

## Resources and license

- The generator and project-card SVG artwork use only Python's standard library; no package installation is required.
- The animated typing line is served by [readme-typing-svg](https://github.com/DenverCoder1/readme-typing-svg), an MIT-licensed project. The template relies on its public service for that animation at runtime. Delete the generated `<picture>` block to remove the service dependency.
- Devicon, Shields.io, and the greeting GIF used by the source profile are not copied or hotlinked here. See [Devicon's licensing notes](https://devicons.io/legal/) and the [Shields.io license](https://github.com/badges/shields).
- This template's code is MIT licensed. MIT requires the license and copyright notices to accompany copies or substantial portions of the licensed software; it does not require a watermark or brand mark. The visible design credit is a courtesy request. The original triangle logo, if supplied, remains the owner's separate asset.

## License

See [LICENSE](LICENSE).
