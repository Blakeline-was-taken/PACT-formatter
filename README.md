# Getting Started & Migration Guide

## How to Install

Most of the tools this program needs are already built directly into Python. However, you will need to install two external library packages to handle the images and show progress bars (that one will most likely be removed soon so you might not actually need to do this later).

### 1. Install Python

If you haven't already, download and install **Python 3** from the official website (python.org). Make sure to check the box that says **"Add Python to PATH"** during the installation process.

### 2. Install the Required Packages

Open your computer's **Terminal** (Mac/Linux) or **Command Prompt** (Windows), type the following command, and press **Enter**:

```bash
pip install -r requirements.txt
```

* **Pillow** is the engine that handles all the heavy lifting for drawing, layering, and color-swapping image assets. This formatter quite literally cannot work without it.
* **tqdm** creates the visual progress bars used by the legacy command-line exporter. But it's clunky and doesn't even work so it's probably gonna go soon.
* **PySide6** provides the native GUI shell.

---

## Upgrading from the Old Formatter

If you have a collection of cards created in the older version of the formatter, follow these steps to migrate your assets and data sheets to the new system.

1. **Move Assets:** Take your old `card_art` and `sigils` folders and place them inside the new `assets/general_assets/` directory.
2. **Place the Old Data Sheets (say that again?):** Grab your old `cards.csv`, `sigils.csv`, and `traits.csv` files and place them in the `data/` folder (replacing the files inside).
3. **Run the Converter:** Open the terminal or command prompt in that folder and run the conversion script by typing:
```bash
python convert_old_formatter_data.py
```

4. **Clean Up and Rename:** The script will create three new files in the main directory. Delete your old files (or back them up) and rename the new ones to remove the `updated_` prefix so the application can read them:
* Rename `updated_cards.csv` to **`cards.csv`**
* Rename `updated_sigils.csv` to **`sigils.csv`**
* Rename `updated_traits.csv` to **`traits.csv`**

*(Alternative: You can leave the names as `updated_cards.csv` etc., but you will need to open your `config.json` configuration file and change the file paths to match those exact names. If you really want to do that for some reason).*

---

## What Changed?

The migration script does a lot of automatic restructuring to prevent a lot of tedious manual editing. Here is a summary of what changed under the hood and why these new data sheets look a little different:

### Changes to Cards (`cards.csv`)

* **Art File section:** The new system no longer uses the card's name to fetch its art, meaning there can now be multiple cards with the same name. The script creates a new **`Art File`** column, which it fills by following the old formatter's naming convention. (for example, a card named "Wild Wolf!" will have "WildWolf.png" in its Art File column).
* **Unified Background Tags:** This new formatter now has a Tags system for cards, sigils and traits. This is useful for a variety of things, and you are encouraged to check out the CSV Data Models section to see what tags exist natively and what they can do. But all the conversion script does is adding the **`bloodless_bg`** tag to cards that had a Bloodless sigil or trait, as that is how it used to work. **Do note that you no longer need a card to have a Bloodless sigil/trait in order for it to have the bloodless background, and vice versa**.

### Changes to Sigils & Traits (`sigils.csv` & `traits.csv`)

* **Bracket Change:** The new text layout engine uses curly brackets instead of square ones to display inline graphics, as square brackets could actually be used by the heavyweight font while curly brackets cannot. The script automatically converts old text codes like `[sigil:TouchOfDeath]` into `{sigil:TouchOfDeath}`.
* **Tags:** Instead of cluttered, individual columns tracking specific behaviors, everything has been streamlined into a single, multi-purpose `Tags` column. The script cleans this up by converting old data toggles:
  * If the sigil image has a matching `_outline` asset, the formatter automatically uses it when a color override is applied. Therefore the `can_be_colored` column is no longer used.
  * If the sigil/trait needs to replace the power value entirely, it gets tagged with `power_sigil`. Note that you can now also do this for health using the `health_sigil` tag.
  * If a sigil has "Conduit" in the name, it gains the **`conduit_sigil`** asset tracker to still use a conduit sigil indicator. Note that those can be turned off by setting the `show_conduit_sigil_indicators` config option to **false**.
  * The script interprets the sigil's description text to know if it acts as a Mox provider, in which case it applies the correct gem overlay tag (**`mox_green`**, **`mox_orange`**, **`mox_blue`**, or **`mox_prism`**). This is used for cards with the mox indicator.

# How to Use

Generating custom cards, sigils, and traits is a three-step process: prepare the data, place the raw image assets, and run the generator script.

## 1. Preparing Data and Assets

Before running the program, ensure data files and visual assets are in the correct directories so the formatter can find them.

### Data CSVs (`/data`)

Raw text data is managed across three files in the `data/` folder:

* **`cards.csv`**: Contains card info.
* **`sigils.csv`**: Contains sigil definitions.
* **`traits.csv`**: Contains trait definitions.

Each of these data sheets have their structure detailed later down in this document in the CSV Data Models section. Make sure they are following that structure before launching the formatter.

### Image Assets (`/assets`)

* **Card Portraits**: Place the image files specified in `cards.csv` (e.g. `DireWolf.png`) directly into `assets/general_assets/card_art/`.
* **Sigil & Trait Icons**: Drop any custom sigil or trait icons (e.g. `GemDependant.png`) into their respective folders inside `assets/general_assets/sigils/` or `assets/general_assets/icons/`.
If they have color in them, then in order to have them probably be recolored when needed (when using the Hint sigil conditional, for instance) you can place a colorless version of that icon using the same name with an "_outline" suffix (e.g. `GemDependant_outline.png`).
---

## 2. Running the Generator

The formatter opens the GUI editor by default:

1. **Launch the Main Script:** Open a terminal in the root directory of the project and run the main entry point:

```bash
python main.py
```

The GUI provides :
1. A Card Editor, letting you create new cards and edit existing ones. You can also change their order manually or using **Sort** to sort them in specific ways.
2. A Sigil/Trait Editor, letting you create new sigils/traits and edit existing ones. Similarly, you can change their order manually or using **Sort**.
3. A Template Editor, which lets you edit the template itself and its config options. This can be for all cards, or for specific kinds of cards under certain temples, tiers and background modifiers. See more in The Configuration Blueprint.
4. An Export Panel, which lets you filter and export multiple cards, sigils, or traits in bulk. This is the preferred way of exporting.

The shell, editors, and legacy CLI are grouped in the `interfaces/` package. The project root has `main.py` as the single application entry point, while renderer and core data-model code are in `model/`.

The legacy command-line exporter remains available:

```bash
python main.py --cli
```

### GUI Error Details

The GUI writes warnings and errors to `error.log` in the project folder. Error dialogs include the operation and relevant file or item context. Expand **Details** to view the traceback. Preview errors are shown in the preview pane, with the full traceback available in its tooltip and in the log.

When using the CLI, select the asset type when prompted:

* `1` for Cards
* `2` for Sigils
* `3` for Traits


3. **Filter What to Export:** You will be asked which specific items you want to export. You have three options:

* **Export All**: Press `Enter` without typing anything.
* **Specific Items**: Type the exact names separated by commas (e.g., `Bullfrog, Axolotl, Squirrel`).
* **Ranges/Arrays**: Use a colon syntax to define bounds (e.g., `Bee:Squirrel` or `Bullfrog:Cat`).

---

## 3. Finding Exports

Once the progress bar completes, all rendered images are compiled inside an `exports/` directory.

### Cards (`exports/cards/`)

Card exports use the card art filename (the `Art File` column). If multiple cards would use the same filename in the same folder, subsequent exports receive `_2`, `_3`, and so on before the extension. Cards can either be exported flat into one folder or sorted into Temple/Tier subfolders:

* **Sorted (Default)**: `exports/cards/[Temple]/[Tier]/[Art_File]` (e.g., `exports/cards/Beast/Common/Bullfrog.png`)
* **Flat**: `exports/cards/[Art_File]`

### Sigils (`exports/sigils/`)

Depending on the export toggles, the formatter can output multiple formatting styles simultaneously:

* `exports/sigils/`: Standard formatted sigil cards.
* `exports/short sigils/`: Compact layout formats.
* `exports/base game sigils/`: Base-game style.
* `exports/sigil patches/`: The raw icon stamped onto a patch background.
* `exports/sigil icons/`: Resized inline icons ready for description text layout.

### Traits (`exports/traits/`)

* `exports/traits/[Trait_Name].png`: Automatically attaches the configured temple traitline graphics (if active) directly above the text block image.

---

# Features

## CSV Data Models

This formatter drives generation using three core CSV data sheets. Below is the precise map of what each data field accepts, how it behaves, and the hidden mechanics it triggers behind the scenes.

### 1. `cards.csv`

This sheet acts as the blueprint for every individual card generated by the formatter.

* **`Card Name`**: The text rendered at the top of the card. The formatter calculates text width dynamically using `name_font_size`. If the name exceeds `name_max_width`, it will automatically shrink the font pixel-by-pixel to prevent asset clipping.
* **`Temple`**: Controls asset routing and the primary palette swap injection. The value maps directly to a matching asset directory (e.g., `assets/beast/` or `assets/undead/`) and pulls its corresponding color palette sheet (`colors.png`).
* **`Tier`**: Defines card rarity (e.g., `common`, `uncommon`, `rare`). It is used to load rarity-specific cardback modifiers (like `uncommon_bg.png`) and hooks into the JSON configuration override hierarchy.
* **`Cost`**: Lists the resources to be printed on the card. Can concatenate multiple different types of resources using a `+` splitting delimiter. Can be gemified similarly to `Power` & `Health` (see below). Supported resource syntaxes include:
  * *Blood*: Formatted as `X blood` (renders a row of X consecutive blood drop icons).
  * *Bones*: Formatted as `X bone`. Renders distinct bones for amounts up to 4, amounts 5 and above stitch together numeric digits and crossbones.
  * *Energy*: Accepts `X energy` (current cells) and/or `Y max` (max cells). Renders a sequential battery bar up to 6 total slots, shifts to numeric rendering beyond 6.
  * *Gems*: Accepts individual or multiple gem types (e.g., `1 emerald`, `2 sapphires + 1 prism`, `3 rubies`). Supports `shattered` modifiers (e.g., `1 shattered emerald`).
  * *Asterisks*: Appends an asterisk icon (`asterisk.png`) to a resource. Can be written inline attached to a resource (e.g., `3 bones*` or `1 blood asterisk`), passed as a separate segment appended after a resource (e.g., `2 energy + *`), or rendered standalone as its own cost if no preceding resource exists (e.g., `*`).
* **`Power` & `Health`**: Dual-purpose fields handling standard values or **Stat Gemification**. Standard values and replacement sigils are centered at `power_center` and `health_center`.
  * *Gemification Syntax*: Formatted as `[gem1]_[gem2]_[value]_[stat]` (can be any number of gems, even 1). For example, `green_5_health` tells the formatter to paste a custom gemmed health background panel, align the physical green and orange mini-gem graphics inside it, and center the text value `5` over the asset using separate gemification coordinates.
* **`Sigils`**: A comma-separated list of sigils to pull from `sigils.csv`. This field features structural wrappers that add conditionals, which completely alter card formatting:
  * *`cell_[SigilName]`*: Embeds the sigil inside a cell structural frame.
  * *`latch_[SigilName]`*: Encapsulates the sigil inside a latch bracket with flanking left/right mechanical heads.
  * *`hint_[SigilName]`*: Makes the sigil use one of the temple's lighter colors and automatically swaps to a matching `_outline` variant when one exists.
  * *`[gem1]_[gem2]_[SigilName]`*: (e.g., `prism_BombSpewer`) Gemifies the sigil slot, works similarly to `Power` & `Health`.
  * *`rainbow` / `tribal`*: Spawns structural divider zones featuring custom descriptive text defined in the configuration.
* **`Traits`**: A comma-separated list of traits pulled from `traits.csv`. Renders a separator graphic (`traitline.png`).
* **`Token`**: A comma-separated list of string values used to inject dynamic data variables into sigil/trait descriptions. Every time the formatter encounters the exact uppercase keyword `TOKEN` inside a description string, it pops the next value from this list and drops it into the layout.
* **`Tags`**: Internal control flags that direct specific changes:
  * *`[name]_bg`*: Injects a background modifier. For example, `bloodless_bg` signals the system to look for background sheets matching `bloodless_bg.png` and apply matching settings from the configuration hierarchy.
  * *`gemified_vanilla`*: Pastes a more vanilla-faithful gemification render onto standard cardbacks before any artwork is drawn.
  * *`conduit_indicator` / `mox_indicator`*: Toggles overlay maps on the upper frame of the card. Renders conduit traces or aligned gems (`mox_green`, `mox_orange`, `mox_blue`, `mox_prism`).
  * *`conduit_sigil_indicator`*: Places a standard `NullConduit` sigil indicator if no specific conduit sigil is assigned.
  * *`force_shortened_format` / `force_base_game_format`*: Skips the [printing formats](#printing-formats) above the one named, even if an earlier one would fit. If the named format doesn't fit, the formats below it are tried as usual.
  * *`display_name=[text]`*: Replaces the name displayed on the card without changing its `Card Name` value. An empty value (`display_name=`) hides the card name entirely.
  * *`[integer]_extra_cell`*: (e.g., `3_extra_cell`) Stacks as many energy cells vertically down the left border of the card frame as indicated in the tag.
  * *`[sigil]_left_symbol` / `[sigil]_right_symbol`*: Places a sigil icon on the bottom-left or bottom-right corner of the card. The sigil must be named exactly the same as the one in `sigils.csv` for this to work, spaces and capitalization included.
  * You are able to create custom tags, which can be useful for sorting or searching cards in the editor, but they will have no rendering effect unless otherwise noted above.
* **`Flavor Text`**: Narrative text strings. Supports explicit line breaks with `\n`. See [Rich Text Formatting](#rich-text-formatting) for inline formatting.
* **`Tribes`**: Space-separated list of structural tribes. Used to display tribe icons on the top-right border of the card art. Also written in the metadata at the top of the card, alongside the `Tier` and `Temple`.
* **`Credit`**: Author or artist attribution text strings, written at the bottom of the card.
* **`Art File`**: The target graphic filename inside the `assets/general_assets/card_art` directory. If the file is missing or blocked, the system uses a `_placeholder_.png` asset as a fallback.

### 2. `sigils.csv` & `traits.csv`

These two sheets define the sub-components of the cards. Both utilize identical structures:

* **`Name`**: Serves as both the name of the sigil and the name of the asset to look for in `assets/general_assets/sigils/`.
* **`Description`**: The informational paragraph. Supports inline formatting; see [Rich Text Formatting](#rich-text-formatting).
* **`Tags`**: Diagnostic metadata values.
    * *`power_sigil` / `health_sigil`*: Replaces the number on the power or health or both with a sigil icon centered at the same point as the corresponding stat.
    * *`conduit_sigil`*: Adds a sigil conduit indicator if one with the same name as this sigil's icon is present in the `assets/general_assets/conduit_sigil_indicators/` folder.
    * *`mox_[color]`* (e.g., `mox_green`, `mox_orange`, `mox_blue`, `mox_prism`): Adds a gem to the mox indicator if the card the sigil is printed onto has one.
    * *`display_name=[text]`*: Replaces the name displayed for a sigil without changing its `Name` value. An empty value (`display_name=`) hides the sigil name.
    * You are able to create custom tags, which can be useful for sorting or searching sigils/traits in the editor, but they will have no rendering effect unless otherwise noted above.

## Rich Text Formatting

Inline formatting is available in rendered text fields: card names, flavor text, metadata, art credits, stats and gemification values, sigil and trait names and descriptions, and conditional labels.

* `{sigil:SigilName}` inserts a sigil image from `assets/general_assets/sigils/`.
* `{icon:IconName}` inserts an icon image from `assets/general_assets/icons/`.
* `{color:ColorName}text{/color}` applies a configured color to the enclosed text. Color names are case-insensitive, and color spans can be nested.
* `\n` starts a new line.

Define named colors in `text_colors` in `config.json`. A color can be an RGB list, a 1-based index into the active temple/tier/background `colors.png` palette, or a palette of RGB colors. A palette cycles through its colors for each non-whitespace character in the span and can contain RGB colors, palette indexes, or a mix of both.

```json
"text_colors": {
  "dark": { "index": 7 },
  "red": [255, 0, 0],
  "gems": [[77, 125, 21], [143, 69, 23], [16, 102, 104]],
  "example": [[182, 20, 20], {"index": 6}, [204, 157, 25]]
}
```

For example, `{color:red}Danger{/color}` displays “Danger” in the configured red color, while `{color:gems}Gemified{/color}` cycles through the RGB colors in `gems`. Whitespace does not advance the color cycle. The `Rich Text` sample card in `cards.csv` demonstrates inline icons, cycling colors, and nested color spans. Inline icons are sized to the actual rendered height of the text glyphs, rather than the font's nominal size.

### Writing rich text in the GUI

The Card Name, Flavor Text and display name fields of the card editor, and the Description and display name fields of the sigil/trait editor, have rich-text shortcuts so you don't have to type the tags by hand:

* Click the **`{ }`** button at the right of the field, press **Ctrl+Space**, or right-click and open **Rich text**.
* **Color**: lists every color in `text_colors` in `config.json`. With text selected, it wraps the selection in `{color:Name}...{/color}`. With no selection, it inserts an empty span with the cursor inside it.
* **Sigil...** / **Icon...**: opens a searchable list with thumbnails and inserts `{sigil:Name}` or `{icon:Name}`.
* **Line break**: inserts `\n`. You can also press **Shift+Enter**.
* **Remove tags from selection**: removes the tags in the selected text and keeps the text itself.

Each insertion can be undone with Ctrl+Z. These shortcuts live in `interfaces/rich_text.py`. To add them to another field, use `RichTextLineEdit` in place of `QLineEdit`.

When selecting cards to export, enter the visible card name without any rich-text tags (for example, `Rich Text`, not `Rich {color:rainbow}Text{/color}`).

---

## The Configuration Blueprint (`config.json`)

The `config.json` file contains all global and temple-specific settings. Configuration is nested by temple, tier, and background modifier. Every setting in a more specific section replaces the same setting from less specific sections.

### Temple, Tier & Modifier Hierarchy

The top-level keys select a temple, the second-level keys select a tier, and the third-level keys select a background modifier. If any of these keys are omitted, the configuration will fall back to the `default` values. Put ordinary global settings in `default.default.default`. For example:

```json
{
    "default": {
        "default": {
            "default": {
                "sigil_bottom_border": 1430
            },
            "bloodless": {
                "power_center": [215, 930]
            }
        },
        "rare": {
            "default": {
                "sigil_bottom_border": 1420
            },
            "bloodless": {
                "sigil_bottom_border": 1410
            }
        }
    },
    "beast": {
        "default": {
            "default": {
                "power_center": [220, 925]
            }
        },
        "rare": {
            "default": {
                "sigil_bottom_border": 1400
            }
        }
    }
}
```

As an easy way to visualize this, imagine that there is 3 slots. One for temple, one for tier and one for modifier. Each of these starts off as being `"default"`, and so the first config layer loaded is the `default.default.default` layer.

The formatter then progressively fills in these slots from left to right, each time stacking the next layer on top of the previous one, if said layer exists. For example, if a card is a Rare Beast card with the `bloodless_bg` tag, configuration is layered in this order:

1. `default.default.default` (global baseline)
2. `beast.default.default` (temple settings)
3. `default.rare.default`, then `beast.rare.default` (tier settings)
4. `default.default.bloodless`, `beast.default.bloodless`, `default.rare.bloodless`, then `beast.rare.bloodless` (modifier settings)

If any of these layers are empty, they are just skipped. The only required layer is `default.default.default`, which is the baseline for all other settings.

### Architectural Core & Global Toggles

* **`assets_dir`**: The root directory containing the asset packages.
* **`cards_file_path` / `sigils_file_path` / `traits_file_path`**: Defines what files the formatter reads the data from.
* **`write_art_credit` / `write_card_metadata`**: Toggles whether credit tags and metadata elements are written on the cards.
* **`show_power_sigil` / `show_health_sigil`**: Toggles the display mode for custom stat replacements. If a card features a stat-modifying sigil, setting these to true replaces standard numbers with full sigil graphics.
* **`show_conduit_sigil_indicators`**: Controls whether to show the conduit sigil indicators (the large sigil bar on top) or not.
* **`display_tribe_icons`**: Controls whether to show tribe icons (small icons on the top right border of the card using icons in `assets/general_assets/tribes`) or not.
* **`center_card_name`**: Switches between centering card titles or anchoring them to the left side using `name_left_border`.
* **`traits_at_bottom`**: Switches between pinning traits to the bottom of the layout frame (`sigil_bottom_border`), or to stack them directly underneath the sigils.

### Printing Formats

The formatter contains three separate rendering formats to ensure content fits cleanly onto the card face. It checks them sequentially based on these configuration flags:

1. **`allow_default_formatting`**: The primary mode. Large, clear sigils, wide descriptions, and full-scale graphics.
2. **`allow_shortened_formatting`**: The first fallback. If default formatting overflows the card boundaries, this flag permits a compact rendering mode that shrinks sigils and condenses line spacing.
3. **`allow_base_game_display`**: The final fallback. If the sigil list still overflows, this flag triggers an *Inscryption*-style layout: it drops the descriptions entirely and grids out standalone raw sigil assets horizontally across the card face.

These three flags in `config.json` are only read by the CLI. The GUI ignores them, since it uses the Export panel's card options instead.

**`allow_card_bottom_removal`** lets the renderer remove the bottom card line when sigils and traits need the room.

### Export Settings

* **`export_sorted_by_folder`**: Automates output organization, sorting generated cards into subdirectories named after their respective temples.
* **`export_color`**: An RGB list (e.g., `[0, 0, 0]`) setting the sigils to a certain color.
* **`export_normal_formatting` / `export_shorter_formatting` / `export_base_game_formatting`**: Standard output filters directing which sigil variants are to be printed.
* **`export_sigil_patches` / `exported_traitline`**: Exports variants of the sigil icons.

### Typography, Color Routing & Scale

* **`font`**: Points to the target `.TTF` font package inside the `data/fonts` directory.
* **`default_tier`**: The baseline tier fallback used whenever a card's tier value is missing or invalid.
* **`[element]_font_size` / `[element]_max_width`**: Global controls handling font dimensions and text wrapping boundaries for names, flavor text, metadata, stats, and sigils.
* **`[element]_color_index`**: Maps structural text elements directly to index slots in the color arrays (`colors.png`). The values match the formatter's internal offset calculations (`index - 1`).
* Inline icon height is measured from the text glyphs in each rendered text field. See [Rich Text Formatting](#rich-text-formatting) for the markup reference.

### Spacing & Grid Boundaries

* **`sigil_img_scale`**: Scale percentage multiplier (e.g., `100` for 1:1 scale) for the size of the sigil art.
* **`allow_colored_sigils`**: Toggles whether sigils retain native colors or are swapped out for monochromatic outline variants.
* **`sigil_img_space` / `sigil_space`**: Defines the canvas boundaries for drawing sigils.
* **`sigil_vertical_spacing` / `traitline_vertical_spacing` / `trait_vertical_spacing`**: Spacing to give the text some air.

### Coordinate Mapping

* **`cost_right_border` / `cost_left_border` / `cost_bottom_border`**: A bounding box that dictates exactly where the card cost renders.
* **`cost_right_border_gemification_displacement`**: Adjusts the right-hand layout margin when costs feature gemification.
* **`*_right_displacement`**: Adjusts how much the next cost image in a given cost should shift to the right when placed.
* **`name_top_border` / `name_left_border` / `flavor_text_top_border` / `flavor_text_left_border` / `flavor_text_right_border` / `metadata_top_border` / `art_credit_top_border`**: Fixed positions for text labels.
* **`indicator_displacement`**: An offset value that shifts flavor text and sigils downwards if an indicator (like conduit or mox) is present.
* **`sigil_top_displacement` / `sigil_left_border` / `sigil_bottom_border`**: Establishes the layout space for rendering sigils and traits. The displacement is added to the flavor text vertical position.
* **`power_center` / `health_center`**: Shared centerpoints for drawing each stat value or its replacement sigil.
* **`extra_cells_top_border` / `extra_cells_left_border`**: Fixed top-left point position for drawing extra cells.
* **`tribes_top_border` / `tribes_left_border`**: Fixed top-left point position for drawing tribe icons.
* **`left_symbol` / `right-symbol`**: Fixed bottom-left and bottom-right positions for drawing sigil symbols.
* **`colorless_symbols`**: Toggles whether sigil symbols should use their colorless `_outline` variants or not. 

### Gemification, Patch & Conditional Bounds

* **`gemification_[stat]_*`**: Bounding dimensions and text layout anchors used when stats are gemified.
* **`gemification_sigil_*` / `cell_sigil_*` / `latch_sigil_*`**: Sets custom vertical adjustments and dictates when the formatter swaps out small, medium, or large background patches based on the size of the sigil.
* **`left_latch_head_border` / `right_latch_head_border`**: Sets precise positionings for the heads of the latchers.
* **`arcane_sigil_*` / `tribal_sigil_*`**: Sets the vertical adjustement and custom text for arcane and tribal sigils.

## Assets & Colors

### Temple Assets vs. General Assets

The `assets/` directory is split into two distinct zones:

* **Temple Folders (e.g., `assets/beast`, `assets/undead`)**: These contain assets unique to a specific card theme. If a card belongs to the Beast temple, the formatter checks the `beast` folder first for its artwork, backgrounds, etc.
* **General Assets (`assets/general_assets`)**: This is the universal folder. If the formatter can't find a specific asset inside a given temple folder, it grabs the standard version from here.

### Image Search Hierarchy (How Files Are Found)

Whenever the formatter draws a card component (like a cardback or a frame modifier), it hunts for the file by combining the card’s **Tier** and **Background Modifier** (defined in the card's `Tags`). It checks directories from the most specific to the most general.

For example, if we are generating a **Rare** card with a **bloodless_bg** tag in the **Beast** temple, the formatter will search for the card background image in this exact order:

1. `assets/beast/rare_bloodless_bg.png` *(Temple + Tier + Modifier)*
2. `assets/beast/rare_bg.png` *(Temple + Tier)*
3. `assets/beast/bloodless_bg.png` *(Temple + Modifier)*
4. `assets/beast/bg.png` *(Temple)*
5. `assets/general_assets/cardbacks/rare_bloodless_bg.png` *(Tier + Modifier)*
6. `assets/general_assets/cardbacks/rare_bg.png` *(Tier)*
7. `assets/general_assets/cardbacks/bloodless_bg.png` *(Modifier)*
8. `assets/general_assets/cardbacks/bg.png` *(usually doesn't exist)*

If it goes through this entire list and finds nothing, it changes the Tier to the default tier (set in `config.json`) and runs the search one more time before giving up.

### Dynamic Palette System (`colors.png`)

There is no need to manually change text or border colors for different card themes. The formatter handles this dynamically using color mapping files named `colors.png`.

Inside `assets/general_assets/`, there is a master `colors.png` sheet. The formatter looks at the pixels in this master file and swaps them out with the corresponding pixels found in the temple's local `colors.png` file. This single file controls the text color for the flavor text, card metadata, artist credits, trait descriptions, and sigil conditionals like tribal or arcane.

Just like image assets, these color sheets can be specialized. The system searches for color maps in the temple folder using the same naming order:

1. `assets/beast/rare_bloodless_colors.png` *(Temple + Tier + Modifier)*
2. `assets/beast/rare_colors.png` *(Temple + Tier)*
3. `assets/beast/bloodless_colors.png` *(Temple + Modifier)*
4. `assets/beast/colors.png` *(Temple)*

---

# Adding Custom Temples & Tiers

Adding a custom temple or tier is as simple as providing the assets for them. 

## Creating a Custom Temple

A **Temple** represents the core visual theme of a card (like Beast, Undead, Tech, or Magick). Creating a new one means adding custom assets and text colors into their own dedicated space.

1. **Create a new folder:** Navigate to the `assets/` directory and create a brand-new folder named after the temple. Ensure the folder name is entirely lowercase (e.g., `assets/alchemy`).
2. **Establish the color scheme:** Copy a `colors.png` file from an existing temple folder and paste it into the new folder. Open it in any image editor to change the pixel blocks to match the new theme's text and outline colors.
3. **Add unique assets:** Whenever this new theme requires a unique card template, drop it directly into this new folder. This will usually include stuff like backgrounds (e.g. `common_bg.png`), colors (e.g. `rare_colors.png`) and extra bits and pieces (e.g. `TRIBAL.png`). The formatter will automatically use these instead of the global versions.
4. **Apply it to cards:** Open `cards.csv` and type the exact name of this new folder (e.g., `Alchemy`) into the `Temple` column for any card that wants to use this temple.
5. **Add temple-specific settings (Optional):** Add a lowercase temple key (e.g., `"alchemy"`) in `config.json`, then add settings under its tier and modifier keys. Only include values that should differ from the shared defaults.

---

### Creating a Custom Tier

Adding a new **Tier** is slightly more complicated, as tiers can be used by multiple temples. They can change a lot about how the card looks, like background graphics, colors, text spacing, etc.

1. **Define the tier name:** Choose a name for this new rarity tier (e.g., `Mythical`).
2. **Create tier-prefixed graphics:** Since tiers are meant to change the look of the card, it will need new images prefixed with its name. For example, dropping `mythical_bg.png` into `general_assets/` will create a generalized background for that tier. Usually this will also require creating temple-based variants of that asset to put into every temple asset folder, mostly because of the power graphic on backgrounds.
3. **Add tier settings (Optional):** If this custom tier requires shifting text around, add the tier under `default` in `config.json`:
```json
{
    "default": {
        "mythical": {
            "default": {
                "sigil_bottom_border": 1350,
                "flavor_text_top_border": 1100
            }
        }
    }
}
```
4. **Assign it in data sheets:** Open `cards.csv` and type the new tier name directly into the `Tier` column for cards that want to use it.
---

# Modifying the GUI

The GUI lives in the `interfaces/` folder. Most changes are made by editing a table. Each editor reads these tables and builds its fields, dropdowns, tooltips and filters from them.

| What you want to change | Where |
|---|---|
| Card tags, sigil/trait tags | `interfaces/registry.py` for `TAGS` |
| Sigil conditionals (cell, latch, tribal...) | `interfaces/registry.py` for `SIGIL_CONDITIONALS` |
| Cost resources and cost filters | `interfaces/registry.py` for `COST_RESOURCES`, `COST_FILTERS` |
| Columns of `cards.csv` | `interfaces/card_editor/data.py` for `CARD_COLUMNS` |
| Template editor settings | `interfaces/template_editor/data.py` for `TEMPLATE_SECTIONS`, `SETTING_TOOLTIPS` |
| Export panel filters | `interfaces/export_panel/data.py` for `CARD_TEXT_FILTERS`, `CARD_LIST_FILTERS`, `STAT_FILTERS` |
| File locations and export folder names | `interfaces/paths.py` |
| Tabs of the main window, window colors | `interfaces/gui.py` for `_tab_definitions()`, `STYLE_SHEET` |

After any change, launch the GUI with `python main.py` and check the affected tab. If something fails, the error and its traceback are written to `error.log`.

## Adding a Tag

Simple on/off tags (like `gemified_vanilla` or `power_sigil`) are listed in `TAGS`, in `interfaces/registry.py`. Add a `TagDefinition` with the tag's exact name, a tooltip, and where it can be used:

```python
TagDefinition(
    "golden_frame",
    "Draw a golden frame around the card.",
    used_by=(CARDS,),                     # or (SIGILS_AND_TRAITS,), or both
),
```

The tag then appears, with its tooltip, in the card editor's tag picker, the sigil/trait editor's tag picker and the export panel's tag filter. Its position in `TAGS` is its position in those lists.

Keep in mind:
* The GUI only offers the tag. For it to change how cards look, the renderer in `model/` must also react to it.
* Tags that carry a value (`bloodless_bg`, `3_extra_cell`, `Airborne_left_symbol`, `display_name=...`) have their own fields in the card editor and are not listed in `TAGS`. Their suffixes are constants near `TAGS` in `registry.py`.

## Adding a Sigil Conditional

Conditionals are listed once in `SIGIL_CONDITIONALS`, in `interfaces/registry.py`. Add a `SigilConditional`:

```python
SigilConditional(
    label="Chain",                       # name shown in the dropdowns
    keyword="Chain",                     # text written in the Sigils column
    style=PREFIX,                        # see the styles below
    template_tooltip="Position chained sigils.",
    template_preview="CHAIN_Template, Template",   # Sigils value used for the template preview
    template_settings={                  # config.json settings and their default values
        "chain_sigil_top_displacement": 0,
        "chain_sigil_bottom_displacement": 0,
    },
),
```

The three styles are:
* `PREFIX`: written in front of a sigil, e.g. `Chain_Airborne` (like Cell, Conduit, Latch and Hint).
* `STANDALONE`: its own entry in the sigil list, e.g. `chain` (like Rainbow and Tribal).
* `GEMIFIED`: written with gem names, e.g. `green_blue_Airborne`. This one already exists and rarely needs changing.

This single entry adds the conditional to:
* the card editor's sigil dropdown, which also reads and writes it in `cards.csv`
* the sigil/trait editor's preview dropdown
* the export panel's check for unknown sigils
* a new subsection of the template editor's **Sigil Conditional** section, showing its `template_settings`

Use `template_title` if that subsection should have a different name than `label` (Rainbow's settings are shown under "Arcane").

The GUI part stops there. The renderer must also know how to draw the conditional (see how `latch`, `rainbow` and `tribal` are handled in `model/cards.py`), and you will usually add its default settings to `config.json` and its image to `assets/general_assets/extras/conditionals/`.

## When `cards.csv` Changes

The card editor builds its form from `CARD_COLUMNS`, in `interfaces/card_editor/data.py`. Each `CardColumn` is one field, in the order they appear in the form:

```python
CardColumn(
    "Rarity Stars", TEXT,                 # CSV header, then the kind of field
    "Number of stars shown on the card.", # tooltip
    label="Stars",                        # optional: text shown instead of the header
    suggestions=COLUMN_VALUES,            # optional: where suggestions come from
),
```

The available kinds of fields:

| Kind | Field |
|---|---|
| `TEXT` | a single line of text |
| `CHOICE` | text with a dropdown of suggestions |
| `ART_FILE` | an image filename with a file picker |
| `STAT` | a number that can be gemified (Power, Health) |
| `COST` | an ordered list of resources joined by ` + ` |
| `SIGIL_LIST` | an ordered list of sigils, each with a possible conditional |
| `LIST` | an ordered list joined by `, ` |
| `SPACE_LIST` | an ordered list joined by spaces (Tribes) |
| `TAGS` | the full card tag editor |

The suggestion sources are `NO_SUGGESTIONS`, `COLUMN_VALUES` (values other cards already use in this column), `SIGIL_NAMES`, `TRAIT_NAMES` and `TRIBE_NAMES`.

What happens to each kind of change:
* **New column:** if it is not in `CARD_COLUMNS`, the card editor still shows it as a plain text field and keeps its values when saving. Add it to `CARD_COLUMNS` to choose its field type, tooltip and position.
* **Renamed column:** rename it in `CARD_COLUMNS` too. If the export panel filters on it, rename it in `interfaces/export_panel/data.py` as well.
* **Removed column:** delete its `CardColumn`.

`sigils.csv` and `traits.csv` must keep their `Name`, `Description` and `Tags` columns. Any other column in them is kept when saving, but is not shown in the editor.

## Adding a Template Setting

The template editor shows the settings listed in `TEMPLATE_SECTIONS`, in `interfaces/template_editor/data.py`. Each section is a `SettingsGroup` holding the settings with their default values, a tooltip, the card values used for its preview, and optional subsections. To add a setting, add its `config.json` key and default value to the right section's `settings`.

The type of control comes from the default value: a number gives a number box, `true`/`false` a checkbox, a pair of numbers an X/Y coordinate, and text a text box. Write a tooltip for the setting in `SETTING_TOOLTIPS` in the same file. Settings ending in common suffixes such as `_font_size` or `_color_index` already get a generic tooltip.

Conditional settings are not listed here: they come from `SIGIL_CONDITIONALS` (see above).

## Adding an Export Filter

The card filters of the export panel are tables at the top of `interfaces/export_panel/data.py`:
* `CARD_TEXT_FILTERS`: a text box matching cards whose column contains the typed text. Each entry is `(label, column, tooltip)`.
* `CARD_LIST_FILTERS`: a multi-value picker with "all" and "only" options. Each entry is `(title, column)`.
* `STAT_FILTERS`: a comparison filter for a stat column, plus a checkbox for the tag of the sigils that replace that stat.

Adding an entry adds the filter to the panel.
