import copy
from os import path
from model import (
    get_color_mapping, apply_temple_colors,
    load_config,
    costs, sigils,
    Image, ImageDraw, ImageFont,
    logging,
    ROOT, ASSETS_DIR, GENERAL_ASSETS_DIR, DEFAULT_CONFIG
)
from model.text import draw_rich_text, get_inline_icon_size, measure_rich_text, strip_rich_text_tags


STAT_GEM_NAMES = {"green", "blue", "orange", "prism"}
MOX_TAGS = ("mox_green", "mox_orange", "mox_blue", "mox_prism")


def tag_values(value):
    """Return normalized, comma-separated tags for exact tag matching."""
    if not value or str(value).strip().casefold() == "none":
        return set()
    return {tag.strip().casefold() for tag in str(value).split(",") if tag.strip()}


def _card_display_name(csv_dict):
    """Return a card's display_name tag value, or its configured name."""
    for raw_tag in str(csv_dict.get("Tags", "")).split(","):
        key, separator, value = raw_tag.strip().partition("=")
        if key.strip().casefold() == "display_name":
            if not separator:
                raise ValueError("The display_name tag must use the format 'display_name=<text>'.")
            return value.strip()
    return csv_dict["Card Name"]


def _font_path(config):
    return ROOT / "data" / "fonts" / f"{config.get('font', DEFAULT_CONFIG['font'])}.TTF"


def parse_stat_gemification(value):
    """Split a gemified stat into its gems, gemification text, and displayed value."""
    parts = []
    start = 0
    in_markup = False
    for index, character in enumerate(value):
        if character == "{":
            in_markup = True
        elif character == "}":
            in_markup = False
        elif character == "_" and not in_markup:
            parts.append(value[start:index])
            start = index + 1
    parts.append(value[start:])

    gems = []
    for part in parts:
        if part.lower() not in STAT_GEM_NAMES:
            break
        gems.append(part.lower())
    if not gems or len(parts) <= len(gems):
        return None

    remaining = parts[len(gems):]
    stat_value = remaining[-1]
    effect = "_".join(remaining[:-1])
    return gems, effect, stat_value


def get_card_asset(asset_name, default_folder, temple, tier=None, bg_modifier=None, fallback_tier=DEFAULT_CONFIG["default_tier"], color_tier=None):
    if color_tier is None:
        color_tier = tier

    prefixes = []
    if tier and bg_modifier:
        prefixes.append(f"{tier}_{bg_modifier}_")
    if tier:
        prefixes.append(f"{tier}_")
    if bg_modifier:
        prefixes.append(f"{bg_modifier}_")
    prefixes.append("")

    directories = [ASSETS_DIR / temple.lower(), GENERAL_ASSETS_DIR / default_folder]
    for prefix in prefixes:
        for directory in directories:
            try:
                image = Image.open(directory / f"{prefix}{asset_name}.png")
            except (FileNotFoundError, PermissionError):
                continue

            try:
                return apply_temple_colors(image, temple, color_tier, bg_modifier)
            except (FileNotFoundError, PermissionError):
                if fallback_tier and fallback_tier != color_tier:
                    try:
                        return apply_temple_colors(image, temple, fallback_tier, bg_modifier)
                    except (FileNotFoundError, PermissionError):
                        continue
                continue

    if fallback_tier and tier != fallback_tier:
        return get_card_asset(asset_name, default_folder, temple, fallback_tier, bg_modifier, fallback_tier, color_tier)
    searched = ", ".join(str(directory / f"{prefix}{asset_name}.png") for prefix in prefixes for directory in directories)
    raise FileNotFoundError(f"Could not find asset {asset_name!r} for temple {temple!r}, tier {tier!r}, background {bg_modifier!r}. Checked: {searched}")

def get_cardback(temple, tier, bg_modifier=None, fallback_tier=None):
    return get_card_asset("bg", "cardbacks", temple, tier, bg_modifier, fallback_tier)

def get_empty_cardback_bottom(temple, tier, bg_modifier=None, fallback_tier=None):
    return get_card_asset("bg_emptybottom", "cardbacks", temple, tier, bg_modifier, fallback_tier)

def get_symbol(temple, tier, bg_modifier=None, right=False, fallback_tier=None):
    if right:
        return get_card_asset("right_symbol", "cardbacks", temple, tier, bg_modifier, fallback_tier)
    else:
        return get_card_asset("left_symbol", "cardbacks", temple, tier, bg_modifier, fallback_tier)

def get_vanilla_gemification(temple, tier, bg_modifier=None, fallback_tier=None):
    return get_card_asset("vanilla_gemify", "extras/gemification", temple, tier, bg_modifier, fallback_tier)

def get_conduit_indicator(temple, tier, bg_modifier=None, fallback_tier=None):
    return get_card_asset("conduit", "extras/indicators", temple, tier, bg_modifier, fallback_tier)

def get_mox_indicator(temple, tier, bg_modifier=None, fallback_tier=None):
    return get_card_asset("mox", "extras/indicators", temple, tier, bg_modifier, fallback_tier)

def get_conduit_mox_indicator(temple, tier, bg_modifier=None, fallback_tier=None):
    return get_card_asset("conduit_mox", "extras/indicators", temple, tier, bg_modifier, fallback_tier)

def get_traitline_image(temple, tier, bg_modifier, fallback_tier=None):
    traitline = get_card_asset("traitline", "cardbacks", temple, tier, bg_modifier, fallback_tier)
    return traitline.resize((traitline.width * 10, traitline.height * 10), Image.NEAREST)


def get_card_art(art_filename, temple, bg_modifier):
    art_path = GENERAL_ASSETS_DIR / "card_art" / art_filename
    try:
        art = Image.open(art_path)
        return apply_temple_colors(art, temple, bg_modifier)
    except (FileNotFoundError, PermissionError) as error:
        logging.warning("Card art %s for temple %r is unavailable; using the placeholder: %s", art_path, temple, error)
        return Image.open(GENERAL_ASSETS_DIR / "card_art" / "_placeholder_.png")


def get_sigil_data(config, csv_dict):
    str_sigils = csv_dict['Sigils'].split(', ') if csv_dict['Sigils'] not in ['None', ''] else []
    str_tokens = csv_dict['Token'].split(', ') if csv_dict['Token'] not in ['None', ''] else []
    str_traits = csv_dict['Traits'].split(', ') if csv_dict['Traits'] not in ['None', ''] else []
    power_sigil = False
    health_sigil = False
    conduit_sigil = False
    mox_provided = []
    token_id = 0

    def handle_sigil_or_trait(sigil, att_list, att_dict, item_type):
        nonlocal token_id, power_sigil, health_sigil, conduit_sigil
        item = None
        conditionals = SigilConditional.get_all_subclasses()
        while conditionals and not item:
            item = conditionals.pop().handle_sigil_entry(config, sigil)
        if item:
            target_obj = getattr(item, 'sigil', None)
        elif sigil in att_dict:
            item = att_dict[sigil].copy()
            target_obj = item
        else:
            card_name = csv_dict.get("Card Name", "(unnamed card)")
            raise ValueError(f"Unknown {item_type} {sigil!r} referenced by card {card_name!r}.")

        att_list.append(item)
        if target_obj:
            if str_tokens:
                for _ in range(target_obj.token_needed):
                    target_obj.addToken(str_tokens[token_id % len(str_tokens)])
                    token_id += 1
            for tag in tag_values(target_obj.tags):
                if tag == "power_sigil":
                    power_sigil = target_obj.sigilImage(config=config)
                elif tag == "health_sigil":
                    health_sigil = target_obj.sigilImage(config=config)
                elif tag == "conduit_sigil":
                    conduit_sigil = target_obj.name.replace(" ", "")
                elif tag in MOX_TAGS:
                    mox_provided.append(tag)

    sigil_list = []
    trait_list = []
    try:
        for sigil in str_sigils:
            handle_sigil_or_trait(sigil, sigil_list, sigils.SIGILS, "sigil")
        for sigil in str_traits:
            handle_sigil_or_trait(sigil, trait_list, sigils.TRAITS, "trait")
    except KeyError as error:
        card_name = csv_dict.get("Card Name", "(unnamed card)")
        raise ValueError(f"Could not resolve sigils or traits for card {card_name!r}: {error}") from error
    return sigil_list, trait_list, power_sigil, health_sigil, conduit_sigil, mox_provided


def print_indicators(config, image, csv_dict, bg_modifier=None, mox_provided=[]):
    need_displacement = False
    card_tags = tag_values(csv_dict.get("Tags", ""))
    if "conduit_indicator" in card_tags:
        conduit_image = get_conduit_indicator(csv_dict["Temple"], csv_dict["Tier"], bg_modifier, config["default_tier"])
        image.paste(conduit_image, (0, 0), conduit_image)
        need_displacement = True
    if "mox_indicator" in card_tags:
        # Here, if need_displacement is true, it means we also already have a conduit indicator in place.
        conduit = "conduit_" if need_displacement else ""
        if conduit:
            mox_image = get_conduit_mox_indicator(csv_dict["Temple"], csv_dict["Tier"], bg_modifier, config["default_tier"])
        else:
            mox_image = get_mox_indicator(csv_dict["Temple"], csv_dict["Tier"], bg_modifier, config["default_tier"])
        image.paste(mox_image, (0, 0), mox_image)

        possible_moxes = MOX_TAGS
        for mox in possible_moxes:
            if mox in card_tags or mox in mox_provided:
                mox_img = Image.open(GENERAL_ASSETS_DIR / "extras" / "indicators" / f"{conduit}{mox}.png")
                image.paste(mox_img, (0, 0), mox_img)
                
        need_displacement = True
    return need_displacement


def print_stat_gemification_indicators(config, image, csv_dict, bg_modifier=None):
    for stat in ["Health", "Power", "Cost"]:
        gemification = parse_stat_gemification(csv_dict[stat])
        if not gemification:
            continue

        gemified_asset = get_card_asset(stat.lower(), "extras/gemification", csv_dict["Temple"], csv_dict["Tier"], bg_modifier, config["default_tier"])
        image.paste(gemified_asset, (0, 0), gemified_asset)
        
        gems_list, _, _ = gemification
        if "prism" in gems_list:
            gem_file = "prism"
        else:
            gem_file = "_".join([g for g in ["green", "orange", "blue"] if g in gems_list])
        gem_image = get_card_asset(gem_file, "extras/gemification", csv_dict["Temple"], csv_dict["Tier"], bg_modifier, config["default_tier"])
        
        gem_x = config[f'gemification_{stat.lower()}_horizontal_center'] - (gem_image.width // 2)
        if stat == "Health":
            gem_y = config[f'gemification_{stat.lower()}_top_border']
        else:
            gem_y = config[f'gemification_{stat.lower()}_bottom_border'] - gem_image.height
            
        image.paste(gem_image, (gem_x, gem_y), gem_image)


def print_card_cost(config, image, csv_dict):
    if csv_dict['Cost'].upper() in ['NONE', '', 'FREE', None]:
        return

    cost = csv_dict['Cost']
    cost_x = config['cost_right_border']
    if "_" in cost:
        cost = cost.lower().split("_").pop()
        cost_x += config["cost_right_border_gemification_displacement"]
        
    cost_images = []
    try:
        parsed_costs = costs.get_cost(cost)
    except (TypeError, ValueError) as error:
        card_name = csv_dict.get("Card Name", "(unnamed card)")
        raise ValueError(f"Invalid cost for card {card_name!r}: {error}") from error
    for c in parsed_costs:
        cost_images.append(apply_temple_colors(c.getCostImage(config), csv_dict['Temple'], csv_dict['Tier']))

    cost_y = config['cost_bottom_border']
    height_to_skip = 0
    for cost_img in reversed(cost_images):
        if cost_x - cost_img.width < config['cost_left_border'] and height_to_skip > 0:
            cost_x = config['cost_right_border']
            cost_y -= height_to_skip + 1
            height_to_skip = 0
        height_to_skip = max(height_to_skip, cost_img.height)
        image.paste(cost_img, (cost_x - cost_img.width, cost_y - cost_img.height), cost_img)
        cost_x -= cost_img.width + 1


def print_extra_cell_indicators(config, image, csv_dict, bg_modifier=None):
    for tag in csv_dict["Tags"].split(","):
        normalized = tag.strip().casefold()
        suffix = "_extra_cell"
        if not normalized.endswith(suffix):
            continue
        count = normalized[:-len(suffix)]
        if not count.isdigit():
            continue

        cells = int(count)
        cell_y = config['extra_cells_top_border']
        cell_image = get_card_asset("extra_cell", "extras/indicators", csv_dict["Temple"], csv_dict["Tier"], bg_modifier, config["default_tier"])
        for _ in range(cells):
            image.paste(cell_image, (config['extra_cells_left_border'], cell_y), cell_image)
            cell_y += cell_image.height - 1


def print_tribes(config, image, csv_dict, bg_modifier=None):
    if csv_dict["Tribes"] and config['display_tribe_icons']:
        pos_y = config['tribes_top_border']
        for tribe in csv_dict["Tribes"].split(" "):
            if tribe:
                icon_path = GENERAL_ASSETS_DIR / "tribes" / f"{tribe.lower()}.png"
                if path.exists(icon_path):
                    tribe_icon = apply_temple_colors(Image.open(icon_path), csv_dict["Temple"], csv_dict["Tier"], bg_modifier)
                else:
                    tribe_icon = apply_temple_colors(Image.open(GENERAL_ASSETS_DIR / "tribes" / "_placeholder_.png"), csv_dict["Temple"], csv_dict["Tier"], bg_modifier)
                tribe_icon = tribe_icon.resize((tribe_icon.width * 5, tribe_icon.height * 5), Image.NEAREST)
                image.paste(tribe_icon, (config['tribes_left_border'], pos_y), tribe_icon)
                pos_y += tribe_icon.height + 5 * config['tribes_vertical_displacement']


def print_symbols(config, image, csv_dict, bg_modifier=None):
    symbols = [False, False] # Left symbol, Right symbol

    for raw_tag in csv_dict["Tags"].split(","):
        tag = raw_tag.strip()
        normalized = tag.casefold()
        if normalized.endswith("_left_symbol"):
            right_symbol = False
            tag_sigil = tag[:-len("_left_symbol")].strip()
        elif normalized.endswith("_right_symbol"):
            right_symbol = True
            tag_sigil = tag[:-len("_right_symbol")].strip()
        else:
            continue
        if not tag_sigil or symbols[right_symbol] or tag_sigil not in sigils.SIGILS:
            continue

        tag_sigil = sigils.SIGILS[tag_sigil].copy()
        symbols[right_symbol] = True
        symbol = get_symbol(csv_dict['Temple'], csv_dict['Tier'], bg_modifier, right_symbol, config["default_tier"]).resize(image.size, Image.NEAREST)
        image.paste(symbol, (0, 0), symbol)
        coord = config[f'{"right" if right_symbol else "left"}_symbol']
        sigil_image = tag_sigil.sigilImage(config=config)
        coord = (coord[0] - sigil_image.width // 2, coord[1] - sigil_image.height // 2)
        sigil_img = tag_sigil.sigilImage(color=(0, 0, 0) if config['colorless_symbols'] else 'black', config=config)
        image = paste_sigil(image, sigil_img, coord)
    return image


def paste_sigil(image, sigil_img, box):
    sigil_img_trans = Image.new("RGBA", image.size)
    sigil_img_trans.paste(sigil_img, box)
    new_img = Image.alpha_composite(image, sigil_img_trans)
    return new_img


def paste_empty_cardback_bottom(config, image, temple, tier, bg_modifier=None):
    if not config["allow_card_bottom_removal"]:
        # If bottom removal is not allowed, return None to indicate failure
        return None
    bottom_image = get_empty_cardback_bottom(temple, tier, bg_modifier, config["default_tier"])
    bottom_image = bottom_image.resize((bottom_image.width * 10, bottom_image.height * 10), Image.NEAREST)
    image.paste(bottom_image, (0, image.height - bottom_image.height), bottom_image)
    return image


def print_card_sigils_and_traits(config, color_map, bg_modifier, image, sigil_y, csv_dict, sigil_list, trait_list, use_shortened_format):
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    # -----------------------
    # Print the sigils
    # -----------------------
    sigil_x = config['sigil_left_border']
    for sigil in sigil_list:
        if isinstance(sigil, SigilConditional):
            sigil_y += sigil.top_displacement
            sigil_y -= sigil_y % 10
            sigil_img = sigil.getImage(config, color_map, csv_dict['Temple'], csv_dict['Tier'], bg_modifier, use_shortened_format)
            overlay = paste_sigil(overlay, sigil_img, (0, sigil_y))
            sigil_y += sigil.bottom_displacement
        else:
            sigil_img = sigil.getImage(shortened_format=use_shortened_format, config=config, color_map=color_map)
            if sigil_y + sigil_img.height > image.height:
                # If the sigil would go off the bottom of the card, return None to indicate failure
                return None
            if sigil_y + sigil_img.height > config['sigil_bottom_border']:
                image = paste_empty_cardback_bottom(config, image, csv_dict['Temple'], csv_dict['Tier'], bg_modifier)
                if image is None:
                    # If the sigils would overlap with the bottom border of the card and bottom removal is not allowed, return None to indicate failure
                    return None
            overlay = paste_sigil(overlay, sigil_img, (sigil_x, sigil_y))
        sigil_y += sigil_img.height + config['sigil_vertical_spacing']

    # -----------------------
    # Print the traits
    # -----------------------
    if len(trait_list) > 0:
        traitline_img = get_traitline_image(csv_dict['Temple'], csv_dict['Tier'], bg_modifier, config["default_tier"])
        trait_images = []
        trait_height = traitline_img.height + config['traitline_vertical_spacing']
        for trait in trait_list:
            trait_img = trait.getImage(color=color_map["trait_color"], config=config, color_map=color_map)
            trait_height += trait_img.height + config['trait_vertical_spacing']
            trait_images.append(trait_img)

        if sigil_y + trait_height > image.height:
            # If the traits would go off the bottom of the card, return None to indicate failure
            return None

        if sigil_y + trait_height > config['sigil_bottom_border']:
            image = paste_empty_cardback_bottom(config, image, csv_dict['Temple'], csv_dict['Tier'], bg_modifier)
            if image is None:
                # If the traits would overlap with the bottom border of the card and bottom removal is not allowed, return None to indicate failure
                return None
            trait_y = sigil_y - (sigil_y % 10) + 10
        else:
            if config['traits_at_bottom']:
                trait_y = config['sigil_bottom_border'] - trait_height
                trait_y -= trait_y % 10
            else:
                trait_y = sigil_y - (sigil_y % 10) + 10

        overlay.paste(traitline_img, ((overlay.width - traitline_img.width) // 2, trait_y))
        trait_y += traitline_img.height + config['traitline_vertical_spacing']
        for trait_img in trait_images:
            overlay.paste(trait_img, (sigil_x, trait_y))
            trait_y += trait_img.height + config['trait_vertical_spacing']

    return Image.alpha_composite(image, overlay)


def _total_width(images):
    """Return the summed width of images."""
    total = 0
    for image in images:
        total += image.width
    return total


def _max_height(images):
    """Return the height of the tallest image (0 if there are none)."""
    tallest = 0
    for image in images:
        if image.height > tallest:
            tallest = image.height
    return tallest


def _merge_base_game_banners(config, color_map, sigil_list, size):
    
    def banner_width(banner):
        width = 0
        for sigil in banner.row_sigils:
            sigil_img = sigil.getImage(base_game=True, config=config, color_map=color_map)
            width += sigil_img.width
        return width

    merged = []
    group = []
    group_width = 0

    def finish_group():
        nonlocal group_width
        if len(group) == 1:
            merged.append(group[0])
        elif len(group) > 1:
            merged.append(group[0].merged_with(group[1:]))
        group.clear()
        group_width = 0

    for sigil in sigil_list:
        key = None
        if isinstance(sigil, SigilConditional) and sigil.base_game_banner:
            key = sigil.base_game_merge_key()

        if key is None:
            finish_group()
            merged.append(sigil)
            continue

        width = banner_width(sigil)
        if group:
            same_kind = group[0].base_game_merge_key() == key
            fits = group_width + width <= size
            if not same_kind or not fits:
                finish_group()

        group.append(sigil)
        group_width += width

    finish_group()
    return merged


def layout_base_game_sigils(config, color_map, bg_modifier, csv_dict, sigil_list, top, card_width):
    sigil_left = config['sigil_left_border']
    size = card_width - sigil_left * 2
    spacing = config['sigil_vertical_spacing']

    placements = []
    row = []
    y = top

    def finish_row():
        nonlocal y, row
        if not row:
            return
        
        space_between = (size - _total_width(row)) / (len(row) + 1)
        x = sigil_left + space_between
        for img in row:
            placements.append((img, int(x), y))
            x += img.width + space_between
        y += _max_height(row) + spacing
        row = []

    for sigil in _merge_base_game_banners(config, color_map, sigil_list, size):
        if isinstance(sigil, SigilConditional):
            sigil_img = sigil.getImage(config, color_map, csv_dict['Temple'], csv_dict['Tier'], bg_modifier, base_game=True)
            if sigil.base_game_banner:
                finish_row()
                y += sigil.top_displacement
                y -= y % 10
                placements.append((sigil_img, 0, y))
                y += sigil.bottom_displacement + sigil_img.height + spacing
                continue
        else:
            sigil_img = sigil.getImage(base_game=True, config=config, color_map=color_map)

        if row and _total_width(row) + sigil_img.width > size:
            finish_row()
        row.append(sigil_img)

    finish_row()

    # y is one spacing below the last sigil (or still at the top if there were none).
    if placements:
        bottom = y - spacing
    else:
        bottom = top
    return placements, bottom


def print_base_game_card(config, color_map, bg_modifier, image, sigil_y, csv_dict, sigil_list, trait_list):
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    
    trait_height = 0
    if len(trait_list) > 0:
        traitline_img = get_traitline_image(csv_dict['Temple'], csv_dict['Tier'], bg_modifier, config["default_tier"])
        trait_images = []
        trait_height = traitline_img.height + config['traitline_vertical_spacing']
        for trait in trait_list:
            trait_img = trait.getImage(color=color_map["trait_color"], config=config, color_map=color_map)
            trait_height += trait_img.height + config['trait_vertical_spacing']
            trait_images.append(trait_img)

    sigil_left = config['sigil_left_border']
    placements, sigils_bottom = layout_base_game_sigils(config, color_map, bg_modifier, csv_dict, sigil_list, sigil_y, image.width)
    total_sigil_height = sigils_bottom - sigil_y
    if sigil_y + total_sigil_height + trait_height > image.height:
        # If the sigils and traits would go off the bottom of the card, return None to indicate failure
        return None
    if sigil_y + total_sigil_height + trait_height > config['sigil_bottom_border']:
        image = paste_empty_cardback_bottom(config, image, csv_dict['Temple'], csv_dict['Tier'], bg_modifier)
        if image is None:
            # If the sigils and traits would overlap with the bottom border of the card and bottom removal is not allowed, return None to indicate failure
            return None
        trait_y = sigil_y + total_sigil_height - ((sigil_y + total_sigil_height) % 10) + 10
    else:
        if config['traits_at_bottom']:
            trait_y = config['sigil_bottom_border'] - trait_height
            trait_y -= trait_y % 10
        else:
            trait_y = sigil_y + total_sigil_height - ((sigil_y + total_sigil_height) % 10) + 10

    for sigil_img, x, y in placements:
        overlay = paste_sigil(overlay, sigil_img, (x, y))

    if len(trait_list) > 0:
        overlay.paste(traitline_img, ((overlay.width - traitline_img.width) // 2, trait_y))
        trait_y += traitline_img.height + config['traitline_vertical_spacing']
        for trait_img in trait_images:
            overlay.paste(trait_img, (sigil_left, trait_y))
            trait_y += trait_img.height + config['trait_vertical_spacing']

    return Image.alpha_composite(image, overlay)


def write_name(config, color_map, image, draw, csv_dict):
    card_name = _card_display_name(csv_dict)
    name_size = config['name_font_size']
    name_y = config['name_top_border']
    name_font = ImageFont.truetype(_font_path(config), name_size)
    name_width = measure_rich_text(card_name, name_font, "black", color_map, config)
    while name_width > config['name_max_width']:
        name_size -= 1
        name_font = ImageFont.truetype(_font_path(config), name_size)
        name_width = measure_rich_text(card_name, name_font, "black", color_map, config)
        name_y += 0.5
    if config["center_card_name"]:
        name_x = (image.width - name_width) // 2
    else:
        name_x = config["name_left_border"]
    draw_rich_text(image, card_name, name_font, (name_x, int(name_y)), "black", color_map, config)


def write_flavor_text(config, color_map, image, draw, csv_dict, need_displacement):
    flavor_text = csv_dict["Flavor Text"]
    flavor_font = ImageFont.truetype(_font_path(config), config['flavor_text_font_size'])
    flavor_text_y = config['flavor_text_top_border'] + (config['indicator_displacement'] if need_displacement else 0)
    if flavor_text != "":
        text_width = config['flavor_text_right_border'] - config['flavor_text_left_border']
        _, text_height, _ = draw_rich_text(
            image, flavor_text, flavor_font, (config['flavor_text_left_border'], flavor_text_y), color_map["flavor_text_color"],
            color_map, config, max_width=text_width, align="center"
        )
        flavor_text_y += text_height
    else:
        flavor_text_y += config['flavor_text_font_size']  # Add a line height even if there's no flavor text to maintain spacing
    return flavor_text_y + config['sigil_top_displacement']


def write_metadata(config, color_map, image, draw, csv_dict):
    metadata_font = ImageFont.truetype(_font_path(config), config['metadata_font_size'])
    description = f"{csv_dict['Tier']} {csv_dict['Temple']}"
    tribes = csv_dict['Tribes'].split(' ') if csv_dict['Tribes'] not in ['None', ''] else []
    if len(tribes) > 0:
        description += " - "
        for tribe in tribes:
            description += tribe + " "
        description = description[:-1]
    desc_y = config['metadata_top_border']
    draw_rich_text(
        image, description, metadata_font, (0, desc_y), color_map["metadata_color"],
        color_map, config, max_width=image.width, align="center"
    )


def write_art_credit(config, color_map, image, draw, csv_dict):
    art_credit_font = ImageFont.truetype(_font_path(config), config['art_credit_font_size'])
    artist_text = f"Art by {csv_dict['Credit']}"
    desc_y = config['art_credit_top_border']
    draw_rich_text(
        image, artist_text, art_credit_font, (0, desc_y), color_map["art_credit_color"],
        color_map, config, max_width=image.width, align="center"
    )


def _stat_text_position(text, font, center, color_map, config):
    """Return a text origin that centers a stat's rendered bounds on a point."""
    width = measure_rich_text(text, font, "black", color_map, config)
    visible_text = strip_rich_text_tags(text).replace(r"\n", "\n")
    lines = visible_text.split("\n") or ["0"]
    line_height = max(font.size, get_inline_icon_size(text, font))
    line_bounds = [font.getbbox(line or "0") for line in lines]
    top = min(bounds[1] + index * line_height for index, bounds in enumerate(line_bounds))
    bottom = max(bounds[3] + index * line_height for index, bounds in enumerate(line_bounds))
    return center[0] - width // 2, center[1] - (top + bottom) // 2


def _centered_image_position(image, center):
    return center[0] - image.width // 2, center[1] - image.height // 2


def write_stats(config, color_map, image, csv_dict, power_sigil, health_sigil, bg_modifier):
    stats_font = ImageFont.truetype(_font_path(config), config['stats_font_size'])
    
    if power_sigil and config['show_power_sigil']:
        image = paste_sigil(image, power_sigil, _centered_image_position(power_sigil, config["power_center"]))
    else:
        power = csv_dict["Power"]
        gemification = parse_stat_gemification(power)
        if gemification:
            power = gemification[2]
        draw_rich_text(
            image, power, stats_font, _stat_text_position(power, stats_font, config["power_center"], color_map, config),
            "black", color_map, config
        )

    if health_sigil and config['show_health_sigil']:
        image = paste_sigil(image, health_sigil, _centered_image_position(health_sigil, config["health_center"]))
    else:
        health = csv_dict["Health"]
        gemification = parse_stat_gemification(health)
        if gemification:
            health = gemification[2]
        draw_rich_text( 
            image, health, stats_font, _stat_text_position(health, stats_font, config["health_center"], color_map, config),
            "black", color_map, config
        )

    return image


def write_stat_gemification_text(config, color_map, image, draw, csv_dict):
    gemification_font = ImageFont.truetype(_font_path(config), config['gemification_font_size'])
    for stat in ["Health", "Power", "Cost"]:
        gemification = parse_stat_gemification(csv_dict[stat])
        if gemification and gemification[1]:
            text = gemification[1]
            text_x = config[f'gemification_{stat.lower()}_text_horizontal_center'] - (measure_rich_text(text, gemification_font, "black", color_map, config) // 2)
            draw_rich_text(image, text, gemification_font, (text_x, config[f'gemification_{stat.lower()}_text_top_border']), "black", color_map, config)


class SigilConditional():
    """
    Sigil entry drawn as a full-width banner (or, for HintConditional, a recolored sigil).

    getImage(..., base_game=True) draws the wrapped sigils in the base game
    style (icon and name), spread across the banner. In the base game layout,
    a banner takes a row of its own, and consecutive banners with the same
    base_game_merge_key() share one banner (see merged_with()). Conditionals
    with base_game_banner = False are placed in the sigil grid like plain sigils.
    """

    base_game_banner = True

    def __init__(self, sigil=None, top_displacement=0, bottom_displacement=0):
        self.sigil = sigil
        # The sigils drawn in this banner: several once merged_with() was used.
        self.row_sigils = []
        if sigil is not None:
            self.row_sigils.append(sigil)
        self.top_displacement = top_displacement
        self.bottom_displacement = bottom_displacement
    
    @classmethod
    def get_all_subclasses(cls):
        """Recursively finds all subclasses down the inheritance tree."""
        subclasses = set(cls.__subclasses__())
        return subclasses.union([s for c in subclasses for s in c.get_all_subclasses()])

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        """
        Each subclass overrides this. 
        Checks if the sigil entry corresponds to its signal, 
        and returns an instance of itself if it does.
        """
        return None

    def base_game_merge_key(self):
        """
        Return what a banner must match to share another's banner in the base
        game layout, or None if it never shares one (banners without a sigil).
        """
        if self.sigil is None:
            return None
        return type(self)

    def merged_with(self, others):
        """Return a copy of this banner that also draws the sigils of others, side by side."""
        merged = copy.copy(self)
        merged.row_sigils = list(self.row_sigils)
        for other in others:
            merged.row_sigils.extend(other.row_sigils)
        return merged

    def _wrapped_images(self, config, color_map, use_shortened_format, base_game):
        """Return the images of the wrapped sigils (only the first one outside the base game layout)."""
        if not base_game:
            sigil_img = self.sigil.getImage(shortened_format=use_shortened_format, config=config, color_map=color_map)
            return [sigil_img]

        images = []
        for sigil in self.row_sigils:
            images.append(sigil.getImage(base_game=True, config=config, color_map=color_map))
        return images

    @staticmethod
    def _paste_wrapped(patch_image, sigil_images, config, base_game, y_offset):
        """
        Paste the wrapped sigils on the banner, each centered vertically (plus y_offset).

        Outside the base game layout the sigil sits at the left border; in it,
        the sigils are spread evenly across the banner like a row of the grid.
        """
        if not base_game:
            sigil_img = sigil_images[0]
            return paste_sigil(patch_image, sigil_img, (config["sigil_left_border"], (patch_image.height - sigil_img.height) // 2 + y_offset))

        size = patch_image.width - config["sigil_left_border"] * 2
        space_between = (size - _total_width(sigil_images)) / (len(sigil_images) + 1)
        x = config["sigil_left_border"] + space_between
        for sigil_img in sigil_images:
            patch_image = paste_sigil(patch_image, sigil_img, (int(x), (patch_image.height - sigil_img.height) // 2 + y_offset))
            x += sigil_img.width + space_between
        return patch_image


class CellConditional(SigilConditional):

    def __init__(self, config, sigil):
        super().__init__(
            sigil,
            top_displacement = config["cell_sigil_top_displacement"],
            bottom_displacement = config["cell_sigil_bottom_displacement"]
        )

    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        sigil_images = self._wrapped_images(config, color_map, use_shortened_format, base_game)
        sigil_height = _max_height(sigil_images)
        if sigil_height < config["cell_sigil_small_max_height"]:
            patch_image = get_card_asset("cell", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        elif sigil_height < config["cell_sigil_medium_max_height"]:
            patch_image = get_card_asset("cell3", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        else:
            patch_image = get_card_asset("cell4", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        return self._paste_wrapped(patch_image, sigil_images, config, base_game, 3)

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if "_" not in sigil_entry:
            return None
        sigil = sigil_entry.split("_")
        if sigil[0].lower() == "cell":
            if sigil[1] in sigils.SIGILS:
                return CellConditional(config, sigils.SIGILS[sigil[1]].copy())
        return None


class ConduitConditional(SigilConditional):

    def __init__(self, config, sigil):
        super().__init__(
            sigil,
            top_displacement = config["conduit_sigil_top_displacement"],
            bottom_displacement = config["conduit_sigil_bottom_displacement"]
        )

    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        sigil_images = self._wrapped_images(config, color_map, use_shortened_format, base_game)
        sigil_height = _max_height(sigil_images)
        if sigil_height < config["conduit_sigil_small_max_height"]:
            patch_image = get_card_asset("conduit", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        elif sigil_height < config["conduit_sigil_medium_max_height"]:
            patch_image = get_card_asset("conduit3", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        else:
            patch_image = get_card_asset("conduit4", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        return self._paste_wrapped(patch_image, sigil_images, config, base_game, 3)

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if "_" not in sigil_entry:
            return None
        sigil = sigil_entry.split("_")
        if sigil[0].lower() == "conduit":
            if sigil[1] in sigils.SIGILS:
                return ConduitConditional(config, sigils.SIGILS[sigil[1]].copy())
        return None


class LatcherConditional(SigilConditional):

    def __init__(self, config, sigil):
        super().__init__(
            sigil,
            top_displacement = config["latch_sigil_top_displacement"],
            bottom_displacement = config["latch_sigil_bottom_displacement"]
        )

    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        sigil_images = self._wrapped_images(config, color_map, use_shortened_format, base_game)
        sigil_height = _max_height(sigil_images)
        if sigil_height < config["latch_sigil_small_max_height"]:
            patch_image = get_card_asset("latch", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        elif sigil_height < config["latch_sigil_medium_max_height"]:
            patch_image = get_card_asset("latch3", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        else:
            patch_image = get_card_asset("latch4", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        latch_head = get_card_asset("latch_head", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        patch_image.paste(latch_head, (config["left_latch_head_border"] - latch_head.width, (patch_image.height - latch_head.height) // 2), latch_head)
        latch_head = latch_head.transpose(Image.FLIP_LEFT_RIGHT)
        patch_image.paste(latch_head, (config["right_latch_head_border"], (patch_image.height - latch_head.height) // 2), latch_head)
        return self._paste_wrapped(patch_image, sigil_images, config, base_game, 2)

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if "_" not in sigil_entry:
            return None
        sigil = sigil_entry.split("_")
        if sigil[0].lower() == "latch":
            if sigil[1] in sigils.SIGILS:
                return LatcherConditional(config, sigils.SIGILS[sigil[1]].copy())
        return None


class HintConditional(SigilConditional):

    base_game_banner = False

    def __init__(self, config, sigil):
        super().__init__(sigil)
    
    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        if base_game:
            # A grid item like any other sigil, just in the hint color.
            return self.sigil.getImage(color=color_map["hint_color"], base_game=True, config=config, color_map=color_map)
        sigil_img = self.sigil.getImage(color=color_map["hint_color"], shortened_format=use_shortened_format, config=config, color_map=color_map)
        patch_image = Image.new("RGBA", (sigil_img.width + config["sigil_left_border"], sigil_img.height), (0, 0, 0, 0))
        return paste_sigil(patch_image, sigil_img, (config["sigil_left_border"], 0))

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if "_" not in sigil_entry:
            return None
        sigil = sigil_entry.split("_")
        if sigil[0].lower() == "hint":
            if sigil[1] in sigils.SIGILS:
                return HintConditional(config, sigils.SIGILS[sigil[1]].copy())
        return None

class GemifyConditional(SigilConditional):

    def __init__(self, config, sigil, gems=[]):
        self.gems = gems
        super().__init__(
            sigil,
            top_displacement = config["gemification_sigil_top_displacement"],
            bottom_displacement = config["gemification_sigil_bottom_displacement"]
        )

    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        sigil_images = self._wrapped_images(config, color_map, use_shortened_format, base_game)
        sigil_height = _max_height(sigil_images)
        if sigil_height < config["gemification_sigil_small_max_height"]:
            patch_image = get_card_asset("sigil", "extras/gemification", temple, tier, bg_modifier, config["default_tier"])
        elif sigil_height < config["gemification_sigil_medium_max_height"]:
            patch_image = get_card_asset("sigil3", "extras/gemification", temple, tier, bg_modifier, config["default_tier"])
        else:
            patch_image = get_card_asset("sigil4", "extras/gemification", temple, tier, bg_modifier, config["default_tier"])
        
        if "prism" in self.gems:
            gem_file = "prism"
        else:
            gem_file = "_".join([g for g in ["green", "orange", "blue"] if g in self.gems])
        if "_" in gem_file:
            gem_file = "sigil_" + gem_file
        gem_image = get_card_asset(gem_file, "extras/gemification", temple, tier, bg_modifier, config["default_tier"])
        
        gem_x = config['gemification_sigil_gems_right_border'] - gem_image.width
        gem_y = (patch_image.height - gem_image.height) // 2
        patch_image.paste(gem_image, (gem_x, gem_y), gem_image)
        
        patch_image = patch_image.resize((patch_image.width * 10, patch_image.height * 10), Image.NEAREST)
        return self._paste_wrapped(patch_image, sigil_images, config, base_game, 2)

    def base_game_merge_key(self):
        """Gemified sigils only share a banner when they have the same gems."""
        return (type(self), frozenset(self.gems))

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if "_" not in sigil_entry:
            return None
        gems = sigil_entry.split("_")
        sigil = gems.pop()
        if set(g.lower() for g in gems) & {"green", "orange", "blue", "prism"}:
            if sigil in sigils.SIGILS:
                return GemifyConditional(config, sigils.SIGILS[sigil].copy(), [g.lower() for g in gems])
        return None


class ArcaneConditional(SigilConditional):

    def __init__(self, config):
        super().__init__(
            top_displacement = config["arcane_sigil_top_displacement"],
            bottom_displacement = config["arcane_sigil_bottom_displacement"]
        )

    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        patch_image = get_card_asset("arcane", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        font = ImageFont.truetype(_font_path(config), config["arcane_font_size"])
        text = config["arcane_text"]
        text_width = measure_rich_text(text, font, color_map["arcane_light_color"], color_map, config)
        text_x = (patch_image.width - text_width) // 2
        draw_rich_text(patch_image, text, font, (text_x - 1, config["arcane_text_y"] + 3), color_map["arcane_light_color"], color_map, config)
        draw_rich_text(patch_image, text, font, (text_x + 1, config["arcane_text_y"]), color_map["arcane_dark_color"], color_map, config)
        return patch_image

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if sigil_entry.lower() == "rainbow":
            return ArcaneConditional(config)
        return None


class TribalConditional(SigilConditional):

    def __init__(self, config):
        super().__init__(
            top_displacement = config["tribal_sigil_top_displacement"],
            bottom_displacement = config["tribal_sigil_bottom_displacement"]
        )

    def getImage(self, config, color_map, temple, tier, bg_modifier, use_shortened_format=False, base_game=False):
        patch_image = get_card_asset("tribal", "extras/conditionals", temple, tier, bg_modifier, config["default_tier"])
        font = ImageFont.truetype(_font_path(config), config["tribal_font_size"])
        text = config["tribal_text"]
        text_width = measure_rich_text(text, font, color_map["tribal_light_color"], color_map, config)
        text_x = (patch_image.width - text_width) // 2
        draw_rich_text(patch_image, text, font, (text_x - 1, config["tribal_text_y"] + 3), color_map["tribal_light_color"], color_map, config)
        draw_rich_text(patch_image, text, font, (text_x + 1, config["tribal_text_y"]), color_map["tribal_dark_color"], color_map, config)
        return patch_image

    @classmethod
    def handle_sigil_entry(cls, config, sigil_entry: str):
        if sigil_entry.lower() == "tribal":
            return TribalConditional(config)
        return None


# Sigil layouts tried in order until the sigils and traits fit.
SIGIL_LAYOUT_KEYS = ("allow_default_formatting", "allow_shortened_formatting", "allow_base_game_display")

# Card tags that skip the sigil layouts above one: {tag: index in SIGIL_LAYOUT_KEYS}.
# Layouts below it are still tried as fallbacks if they are allowed.
FORCED_LAYOUT_TAGS = {
    "force_shortened_format": 1,
    "force_base_game_format": 2,
}


def forced_layout_index(card_tags):
    """Return the index of the layout a card's tags force (the lowest one if several), or 0."""
    forced_index = 0
    for tag, index in FORCED_LAYOUT_TAGS.items():
        if tag in card_tags and index > forced_index:
            forced_index = index
    return forced_index


def create_card(csv_dict, config_override=None, formatting=None):
    # Parse the tags
    raw_tags = csv_dict.get('Tags', '')
    tags = [t.strip().lower() for t in raw_tags.split(',')] if raw_tags not in ['None', ''] else []

    # Extract background modifier
    bg_modifier = ""
    for tag in tags:
        if tag.endswith("_bg"):
            bg_modifier = tag.replace("_bg", "")
            break

    # Pass the modifier to config, color map, and image loaders
    if config_override is not None:
        config = config_override
    else:
        config = load_config(csv_dict['Temple'], csv_dict['Tier'], bg_modifier)
        
    if formatting is not None:
        formatting_config = {}
        for key in SIGIL_LAYOUT_KEYS:
            formatting_config[key] = bool(formatting.get(key, False))
        config = config.copy()
        config.update(formatting_config)
    color_map = get_color_mapping(csv_dict['Temple'], csv_dict['Tier'], bg_modifier, config)
    
    # Get sigil and trait list
    sigil_list, trait_list, power_sigil, health_sigil, conduit_sigil, mox_provided = get_sigil_data(config, csv_dict)

    # Get cardback
    image = get_cardback(csv_dict['Temple'], csv_dict['Tier'], bg_modifier, config["default_tier"])

    # Add gemification indicator if needed
    card_tags = tag_values(raw_tags)
    if "gemified_vanilla" in card_tags:
        vanilla_gemification = get_vanilla_gemification(csv_dict['Temple'], csv_dict['Tier'], bg_modifier, config["default_tier"])
        image.paste(vanilla_gemification, (0, 0), vanilla_gemification)

    # Add the art
    card_art = get_card_art(csv_dict['Art File'], csv_dict['Temple'], bg_modifier)
    image.paste(card_art, mask=card_art)

    # Add indicators for conduit and mox
    need_displacement = print_indicators(config, image, csv_dict, bg_modifier, mox_provided)

    # Generate and add the cost
    print_card_cost(config, image, csv_dict)

    # Add stat gemification indicators
    print_stat_gemification_indicators(config, image, csv_dict, bg_modifier)

    # Add extra cell indicators
    print_extra_cell_indicators(config, image, csv_dict, bg_modifier)

    # ----------------------------------------------------
    # Resize the card
    # ----------------------------------------------------
    image = image.resize((image.width * 10, image.height * 10), Image.NEAREST)

    # Add tribe icons
    print_tribes(config, image, csv_dict, bg_modifier)

    # Add symbols
    image = print_symbols(config, image, csv_dict, bg_modifier)

    # TODO: Temple/rarity-based values
    draw = ImageDraw.Draw(image)
    # Write the name
    write_name(config, color_map, image, draw, csv_dict)
    # Write the flavor text and get the top border for sigils
    sigil_y = write_flavor_text(config, color_map, image, draw, csv_dict, need_displacement)
    # Write the metadata
    if config['write_card_metadata']:
        write_metadata(config, color_map, image, draw, csv_dict)
    # Write art credit
    if config['write_art_credit']:
        write_art_credit(config, color_map, image, draw, csv_dict)

    # If a tag calls for it, add a null conduit sigil indicator
    if not conduit_sigil and "conduit_sigil_indicator" in card_tags:
        conduit_sigil = "NullConduit"

    # Print the sigil conduit indicator
    if config['show_conduit_sigil_indicators'] and conduit_sigil:
        conduit_img_path = GENERAL_ASSETS_DIR / "conduit_sigil_indicators" / f"{conduit_sigil}.png"
        try:
            conduit_img = Image.open(conduit_img_path)
            conduit_x = (image.width - conduit_img.width) // 2
            image = paste_sigil(image, conduit_img, (conduit_x, sigil_y - config['sigil_vertical_spacing']))
            sigil_y += conduit_img.height
        except (FileNotFoundError, PermissionError):
            logging.warning(f'Warning: Conduit sigil indicator "{conduit_img_path}" not found.')
            try:
                conduit_img_path = GENERAL_ASSETS_DIR / "conduit_sigil_indicators" / "NullConduit.png"
                conduit_img = Image.open(conduit_img_path)
                conduit_x = (image.width - conduit_img.width) // 2
                image = paste_sigil(image, conduit_img, (conduit_x, sigil_y - config['sigil_vertical_spacing']))
                sigil_y += conduit_img.height
            except (FileNotFoundError, PermissionError):
                pass

    # A force_*_format tag skips the layouts above the one it names, and allows that one.
    first_layout = forced_layout_index(card_tags)
    printing_formats = []
    for index, key in enumerate(SIGIL_LAYOUT_KEYS):
        is_forced_layout = index == first_layout
        is_later_enabled_layout = index > first_layout and config[key]
        printing_formats.append(is_forced_layout or is_later_enabled_layout)

    success = False
    # Try default formatting
    if printing_formats[0]:
        image_default = print_card_sigils_and_traits(config, color_map, bg_modifier, image, sigil_y, csv_dict, sigil_list, trait_list, use_shortened_format=False)
        if image_default is not None:
            image = image_default
            success = True
    # Try shortened formatting
    if not success and printing_formats[1]:
        image_shortened = print_card_sigils_and_traits(config, color_map, bg_modifier, image, sigil_y, csv_dict, sigil_list, trait_list, use_shortened_format=True)
        if image_shortened is not None:
            image = image_shortened
            success = True
    # Try base game formatting
    if not success and printing_formats[2]:
        image_base_game = print_base_game_card(config, color_map, bg_modifier, image, sigil_y, csv_dict, sigil_list, trait_list)
        if image_base_game is not None:
            image = image_base_game
            success = True
    # If no formatting method worked, raise an error
    if not success:
        raise RuntimeError(f"Could not fit sigils and traits on card {csv_dict['Card Name']} with any formatting option.")

    # Write the stats
    image = write_stats(config, color_map, image, csv_dict, power_sigil, health_sigil, bg_modifier)

    # Write stat gemification text if needed
    draw = ImageDraw.Draw(image)
    write_stat_gemification_text(config, color_map, image, draw, csv_dict)

    return image
