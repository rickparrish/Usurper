"""Core game logic for Usurper ReLoaded - combat, leveling, dungeon events."""

import random
from models import (
    db, Player, Monster, Item, InventoryItem, NewsEntry, Mail,
    RACE_BONUSES, CLASS_BONUSES, LEVEL_XP, SPELLS, SPELLCASTER_CLASSES
)


def create_character(player, name, race, player_class, sex):
    """Initialize a new character with race/class bonuses."""
    player.name = name
    player.race = race
    player.player_class = player_class
    player.sex = sex
    player.level = 1
    player.experience = 0
    player.gold = 100
    player.bank_gold = 0
    player.healing_potions = 2

    # Base stats
    base_str = 10
    base_def = 10
    base_sta = 10
    base_agi = 10
    base_cha = 10
    base_dex = 10
    base_wis = 10
    base_hp = 50
    base_mana = 0

    # Apply race bonuses
    rb = RACE_BONUSES.get(race, [0]*9)
    base_str += rb[0]
    base_def += rb[1]
    base_sta += rb[2]
    base_agi += rb[3]
    base_cha += rb[4]
    base_dex += rb[5]
    base_wis += rb[6]
    base_hp += rb[7]
    base_mana += rb[8]

    # Apply class bonuses
    cb = CLASS_BONUSES.get(player_class, [0]*9)
    base_str += cb[0]
    base_def += cb[1]
    base_sta += cb[2]
    base_agi += cb[3]
    base_cha += cb[4]
    base_dex += cb[5]
    base_wis += cb[6]
    base_hp += cb[7]
    base_mana += cb[8]

    player.strength = max(1, base_str)
    player.defence = max(1, base_def)
    player.stamina = max(1, base_sta)
    player.agility = max(1, base_agi)
    player.charisma = max(1, base_cha)
    player.dexterity = max(1, base_dex)
    player.wisdom = max(1, base_wis)
    player.hp = max(10, base_hp)
    player.max_hp = max(10, base_hp)

    # Mana for spellcasters
    if player_class in SPELLCASTER_CLASSES:
        player.mana = max(10, base_mana + 20)
        player.max_mana = player.mana
    else:
        player.mana = max(0, base_mana)
        player.max_mana = player.mana

    # Daily limits
    player.fights_remaining = 20
    player.player_fights = 3
    player.thefts_remaining = 2
    player.brawls_remaining = 2

    # Starting spells for spellcasters
    if player_class == 'Magician':
        player.spells_known = '1'  # Magic Missile
    elif player_class == 'Cleric':
        player.spells_known = '2'  # Heal
    elif player_class == 'Paladin':
        player.spells_known = '2'  # Heal
    elif player_class == 'Sage':
        player.spells_known = '1,2'  # Magic Missile + Heal
    elif player_class == 'Alchemist':
        player.spells_known = '11'  # Acid Splash


def level_up(player):
    """Level up a player, granting stat increases."""
    if not player.can_level_up():
        return False, "Not enough experience to level up."

    if player.level >= 30:
        return False, "You have reached the maximum level."

    player.level += 1

    # Stat increases based on class
    hp_gain = random.randint(3, 8)
    str_gain = random.randint(0, 2)
    def_gain = random.randint(0, 2)

    if player.player_class in ['Warrior', 'Barbarian']:
        hp_gain += random.randint(2, 5)
        str_gain += 1
    elif player.player_class in ['Paladin', 'Ranger']:
        hp_gain += random.randint(1, 3)
    elif player.player_class in ['Magician', 'Sage']:
        hp_gain += random.randint(0, 2)
    elif player.player_class == 'Assassin':
        str_gain += 1

    # Mana gain for casters
    mana_gain = 0
    if player.player_class in SPELLCASTER_CLASSES:
        mana_gain = random.randint(3, 8) + player.wisdom // 5
        if player.player_class in ['Magician', 'Sage']:
            mana_gain += random.randint(2, 5)

    player.max_hp += hp_gain
    player.hp = player.max_hp
    player.strength += str_gain
    player.defence += def_gain
    player.stamina += random.randint(0, 2)
    player.agility += random.randint(0, 1)
    player.dexterity += random.randint(0, 1)
    player.wisdom += random.randint(0, 1)
    player.max_mana += mana_gain
    player.mana = player.max_mana

    # Full heal on level up
    player.hp = player.max_hp
    player.mana = player.max_mana

    # Learn new spells at certain levels
    if player.player_class in SPELLCASTER_CLASSES:
        for spell_id, spell in SPELLS.items():
            if (spell['min_level'] <= player.level and
                player.player_class in spell['classes'] and
                not player.knows_spell(spell_id)):
                player.learn_spell(spell_id)
                break  # Learn one spell per level

    return True, f"Congratulations! You are now level {player.level}!"


def get_dungeon_monster(dungeon_level):
    """Select a random monster appropriate for the dungeon level."""
    monsters = Monster.query.filter(
        Monster.min_dungeon_level <= dungeon_level,
        Monster.max_dungeon_level >= dungeon_level
    ).all()

    if not monsters:
        # Fallback: get any monster
        monsters = Monster.query.all()

    if not monsters:
        return None

    monster = random.choice(monsters)

    # Scale monster stats based on dungeon level
    scale = 1.0 + (dungeon_level - monster.min_dungeon_level) * 0.15
    return {
        'id': monster.id,
        'name': monster.name,
        'hp': int(monster.hp * scale),
        'max_hp': int(monster.hp * scale),
        'strength': int(monster.strength * scale),
        'defence': int(monster.defence * scale),
        'weapon_power': int(monster.weapon_power * scale),
        'armor_power': int(monster.armor_power * scale),
        'experience': int(monster.experience * scale),
        'gold': int(monster.gold * scale * random.uniform(0.7, 1.3)),
        'phrase': monster.phrase,
        'weapon_name': monster.weapon_name,
        'is_poisonous': monster.is_poisonous,
        'has_disease': monster.has_disease,
        'magic_level': monster.magic_level,
        'aggression': monster.aggression,
        'drop_item_id': monster.drop_item_id,
    }


def calculate_attack(attacker_strength, attacker_weapon_power, attacker_level):
    """Calculate attack damage."""
    base = attacker_strength + attacker_weapon_power
    level_bonus = attacker_level * 2
    variation = random.randint(-base // 4, base // 4) if base > 4 else random.randint(0, 2)
    return max(1, base + level_bonus + variation)


def calculate_defense(defender_defence, defender_armor_power):
    """Calculate defense reduction."""
    base = defender_defence + defender_armor_power
    variation = random.randint(0, base // 3) if base > 3 else 0
    return max(0, base + variation)


def combat_round(player, monster):
    """Execute one round of player vs monster combat. Returns combat log messages."""
    log = []

    # Player attacks
    player_attack = calculate_attack(player.strength, player.weapon_power, player.level)
    monster_def = calculate_defense(monster['defence'], monster['armor_power'])
    player_damage = max(1, player_attack - monster_def)

    # Critical hit chance based on dexterity
    if random.randint(1, 100) <= 5 + player.dexterity // 3:
        player_damage = int(player_damage * 1.5)
        log.append(f"**Critical hit!** You strike the {monster['name']} for {player_damage} damage!")
    else:
        log.append(f"You attack the {monster['name']} for {player_damage} damage.")

    monster['hp'] -= player_damage

    if monster['hp'] <= 0:
        log.append(f"You have slain the {monster['name']}!")
        return log, 'victory'

    # Monster attacks
    monster_attack = calculate_attack(monster['strength'], monster['weapon_power'], 0)
    player_def = calculate_defense(player.defence, player.armor_power)
    monster_damage = max(1, monster_attack - player_def)

    # Monster critical
    if random.randint(1, 100) <= 5:
        monster_damage = int(monster_damage * 1.5)
        log.append(f"**Critical hit!** The {monster['name']} strikes you for {monster_damage} damage!")
    else:
        log.append(f"The {monster['name']} attacks you for {monster_damage} damage.")

    player.hp -= monster_damage

    # Poison chance
    if monster['is_poisonous'] and random.randint(1, 100) <= 15:
        player.is_poisoned = True
        log.append(f"The {monster['name']} has poisoned you!")

    if player.hp <= 0:
        player.hp = 0
        log.append(f"You have been defeated by the {monster['name']}!")
        return log, 'defeat'

    return log, 'ongoing'


def process_victory(player, monster):
    """Process rewards after defeating a monster."""
    messages = []

    # Experience
    xp_gain = monster['experience']
    player.experience += xp_gain
    messages.append(f"You gained {xp_gain} experience points.")

    # Gold
    gold_gain = monster['gold']
    if gold_gain > 0:
        player.gold += gold_gain
        messages.append(f"You found {gold_gain} gold coins.")

    # Stats
    player.monster_kills += 1

    # Item drop chance
    if monster['drop_item_id'] and random.randint(1, 100) <= 20:
        item = db.session.get(Item, monster['drop_item_id'])
        if item:
            inv_count = InventoryItem.query.filter_by(player_id=player.id).count()
            if inv_count < 15:
                inv_item = InventoryItem(player_id=player.id, item_id=item.id)
                db.session.add(inv_item)
                messages.append(f"The {monster['name']} dropped a {item.name}!")

    # Random dungeon item find
    if random.randint(1, 100) <= 10:
        dungeon_items = Item.query.filter_by(in_dungeon=True).filter(
            Item.min_level <= player.level,
            Item.max_level >= player.level
        ).all()
        if dungeon_items:
            found_item = random.choice(dungeon_items)
            inv_count = InventoryItem.query.filter_by(player_id=player.id).count()
            if inv_count < 15:
                inv_item = InventoryItem(player_id=player.id, item_id=found_item.id)
                db.session.add(inv_item)
                messages.append(f"You discovered a {found_item.name} hidden in the dungeon!")

    # Level up check
    if player.can_level_up():
        messages.append("You feel ready to visit the Level Master!")

    # Add news
    news = NewsEntry(
        player_id=player.id,
        category='combat',
        message=f"{player.name} defeated a {monster['name']} in the dungeons."
    )
    db.session.add(news)

    return messages


def process_defeat(player, monster):
    """Process consequences of being defeated."""
    messages = []

    # Lose some experience
    xp_loss = max(0, player.experience // 20)
    player.experience = max(0, player.experience - xp_loss)
    if xp_loss > 0:
        messages.append(f"You lost {xp_loss} experience points.")

    # Lose some gold
    gold_loss = max(0, player.gold // 10)
    player.gold = max(0, player.gold - gold_loss)
    if gold_loss > 0:
        messages.append(f"You lost {gold_loss} gold coins.")

    # Restore some HP
    player.hp = max(1, player.max_hp // 4)
    player.monster_defeats += 1

    messages.append("You wake up back in town, bruised but alive.")

    # Add news
    news = NewsEntry(
        player_id=player.id,
        category='combat',
        message=f"{player.name} was defeated by a {monster['name']} in the dungeons."
    )
    db.session.add(news)

    return messages


def use_healing_potion(player):
    """Use a healing potion."""
    if player.healing_potions <= 0:
        return False, "You don't have any healing potions!"

    player.healing_potions -= 1
    heal_amount = player.max_hp // 3 + random.randint(5, 15)
    player.hp = min(player.max_hp, player.hp + heal_amount)
    return True, f"You drink a healing potion and recover {heal_amount} HP."


def cast_spell(player, spell_id, monster=None):
    """Cast a spell during combat."""
    if not player.knows_spell(spell_id):
        return False, "You don't know that spell!", 0

    spell = SPELLS.get(spell_id)
    if not spell:
        return False, "Invalid spell!", 0

    if player.mana < spell['mana_cost']:
        return False, "Not enough mana!", 0

    player.mana -= spell['mana_cost']

    if spell['type'] == 'attack':
        damage = (player.wisdom * 2 + player.level * 3 +
                  random.randint(5, 15 + player.level))
        if monster and monster.get('magic_resistance', 0) > 0:
            damage = max(1, damage - monster['magic_resistance'])
        return True, f"You cast {spell['name']}!", damage

    elif spell['type'] == 'heal':
        heal_amount = (player.wisdom * 2 + player.level * 2 +
                       random.randint(10, 20 + player.level))
        player.hp = min(player.max_hp, player.hp + heal_amount)
        return True, f"You cast {spell['name']} and recover {heal_amount} HP!", 0

    elif spell['type'] == 'buff':
        buff_amount = player.wisdom + player.level
        # Temporary defense boost - stored in session during combat
        return True, f"You cast {spell['name']} and feel more protected! (+{buff_amount} defense)", 0

    elif spell['type'] == 'cure':
        player.is_poisoned = False
        player.is_blind = False
        player.has_plague = False
        return True, f"You cast {spell['name']} and feel cleansed!", 0

    return False, "Spell failed!", 0


def dungeon_event(player, dungeon_level):
    """Generate a random dungeon event (non-combat)."""
    events = [
        {
            'type': 'gold',
            'message': "You find a small pouch of gold coins hidden in a crevice.",
            'effect': lambda p, dl: setattr(p, 'gold', p.gold + random.randint(5, 20) * dl)
        },
        {
            'type': 'trap',
            'message': "You trigger a hidden trap!",
            'effect': lambda p, dl: setattr(p, 'hp', max(1, p.hp - random.randint(3, 10)))
        },
        {
            'type': 'fountain',
            'message': "You discover a healing fountain and drink deeply.",
            'effect': lambda p, dl: setattr(p, 'hp', min(p.max_hp, p.hp + random.randint(10, 25)))
        },
        {
            'type': 'nothing',
            'message': "The dungeon passage is eerily quiet. You continue onward.",
            'effect': lambda p, dl: None
        },
        {
            'type': 'shrine',
            'message': "You find a glowing shrine and feel spiritually refreshed.",
            'effect': lambda p, dl: setattr(p, 'mana', min(p.max_mana, p.mana + random.randint(5, 15)))
        },
        {
            'type': 'gold',
            'message': "You discover a skeleton clutching a coin purse.",
            'effect': lambda p, dl: setattr(p, 'gold', p.gold + random.randint(10, 30) * dl)
        },
        {
            'type': 'potion',
            'message': "You find a healing potion on the ground!",
            'effect': lambda p, dl: setattr(p, 'healing_potions', p.healing_potions + 1)
        },
    ]

    event = random.choice(events)
    event['effect'](player, dungeon_level)
    return event


def heal_at_inn(player):
    """Rest at the inn to recover HP/mana."""
    cost = player.level * 5 + 10
    if player.gold < cost:
        return False, f"You need {cost} gold to rest at the inn."

    player.gold -= cost
    heal = player.max_hp // 2
    mana_heal = player.max_mana // 2
    player.hp = min(player.max_hp, player.hp + heal)
    player.mana = min(player.max_mana, player.mana + mana_heal)
    return True, f"You rest at the inn and recover {heal} HP and {mana_heal} mana. (Cost: {cost} gold)"


def bank_deposit(player, amount):
    """Deposit gold in the bank."""
    if amount <= 0:
        return False, "Invalid amount."
    if amount > player.gold:
        return False, "You don't have that much gold."
    player.gold -= amount
    player.bank_gold += amount
    return True, f"Deposited {amount} gold. Bank balance: {player.bank_gold}"


def bank_withdraw(player, amount):
    """Withdraw gold from the bank."""
    if amount <= 0:
        return False, "Invalid amount."
    if amount > player.bank_gold:
        return False, "You don't have that much gold in the bank."
    player.bank_gold -= amount
    player.gold += amount
    return True, f"Withdrew {amount} gold. Gold in hand: {player.gold}"


def buy_item(player, item_id):
    """Buy an item from a shop."""
    item = db.session.get(Item, item_id)
    if not item:
        return False, "Item not found."
    if not item.in_shop:
        return False, "That item is not for sale."
    if player.gold < item.value:
        return False, f"You need {item.value} gold. You have {player.gold}."

    inv_count = InventoryItem.query.filter_by(player_id=player.id).count()
    if inv_count >= 15:
        return False, "Your inventory is full! (Max 15 items)"

    if not item.can_be_used_by(player):
        return False, "You cannot use this item."

    player.gold -= item.value
    inv_item = InventoryItem(player_id=player.id, item_id=item.id)
    db.session.add(inv_item)
    return True, f"You purchased {item.name} for {item.value} gold."


def sell_item(player, inventory_item_id):
    """Sell an item from inventory."""
    inv_item = db.session.get(InventoryItem, inventory_item_id)
    if not inv_item or inv_item.player_id != player.id:
        return False, "Item not found in your inventory."

    item = inv_item.item
    sell_price = item.value // 2

    # Unequip if equipped
    for slot in ['weapon', 'shield', 'head', 'body', 'arms', 'hands',
                 'legs', 'feet', 'waist', 'neck', 'face', 'around_body']:
        if getattr(player, f'equipped_{slot}') == item.id:
            setattr(player, f'equipped_{slot}', None)
            player.recalculate_equipment_power()
            break

    player.gold += sell_price
    db.session.delete(inv_item)
    return True, f"You sold {item.name} for {sell_price} gold."


def equip_item(player, inventory_item_id):
    """Equip an item from inventory."""
    inv_item = db.session.get(InventoryItem, inventory_item_id)
    if not inv_item or inv_item.player_id != player.id:
        return False, "Item not found in your inventory."

    item = inv_item.item
    slot = item.get_slot()
    if not slot:
        return False, f"{item.name} cannot be equipped."

    if not item.can_be_used_by(player):
        return False, "You cannot use this item."

    # Equip
    setattr(player, f'equipped_{slot}', item.id)
    player.recalculate_equipment_power()
    return True, f"You equipped {item.name}."


def unequip_item(player, slot):
    """Unequip an item from a slot."""
    item_id = getattr(player, f'equipped_{slot}', None)
    if not item_id:
        return False, "Nothing equipped in that slot."

    item = db.session.get(Item, item_id)
    setattr(player, f'equipped_{slot}', None)
    player.recalculate_equipment_power()
    name = item.name if item else "item"
    return True, f"You unequipped {name}."


def daily_maintenance(player):
    """Reset daily limits - called when player logs in on a new day."""
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    if player.last_maintenance and (now - player.last_maintenance) < timedelta(hours=20):
        return False

    player.fights_remaining = 20
    player.player_fights = 3
    player.thefts_remaining = 2
    player.brawls_remaining = 2
    player.hp = player.max_hp
    player.mana = player.max_mana
    player.last_maintenance = now

    # Bank interest
    if player.bank_gold > 0:
        interest = max(1, player.bank_gold // 100)
        player.bank_gold += interest

    return True


def get_leaderboard():
    """Get top players by experience."""
    return Player.query.filter_by(is_npc=False).order_by(
        Player.level.desc(), Player.experience.desc()
    ).limit(20).all()


def send_mail(sender, receiver_name, subject, message):
    """Send mail to another player."""
    receiver = Player.query.filter_by(name=receiver_name).first()
    if not receiver:
        return False, f"Player '{receiver_name}' not found."

    mail = Mail(
        sender_id=sender.id,
        receiver_id=receiver.id,
        subject=subject,
        message=message
    )
    db.session.add(mail)
    return True, f"Mail sent to {receiver_name}."
