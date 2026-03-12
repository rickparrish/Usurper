"""Usurper ReLoaded - Web Edition

A fantasy RPG game, converted from BBS door game to web application.
Original by Jakob Dangarden, web conversion for modern access.
"""

import os
import random
from datetime import datetime, timezone

from flask import (Flask, render_template, redirect, url_for, flash, request,
                   session, jsonify)
from flask_login import (LoginManager, login_user, logout_user, login_required,
                          current_user)
from werkzeug.security import generate_password_hash

from models import (
    db, User, Player, Item, InventoryItem, Monster, Mail, NewsEntry,
    GameConfig, RACES, CLASSES, RACE_BONUSES, CLASS_BONUSES,
    SPELLCASTER_CLASSES, SPELLS, LEVEL_XP, EQUIPMENT_SLOTS, ITEM_TYPES
)
import game as game_logic
from seed import seed_all

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', os.urandom(32).hex())
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'usurper.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def get_player():
    """Get the current user's player character."""
    if not current_user.is_authenticated:
        return None
    return Player.query.filter_by(user_id=current_user.id).first()


# --- Context processor for templates ---
@app.context_processor
def inject_game_data():
    player = get_player() if current_user.is_authenticated else None
    town_name = GameConfig.get('town_name', 'Dolingen')
    return {
        'player': player,
        'town_name': town_name,
        'RACES': RACES,
        'CLASSES': CLASSES,
        'SPELLS': SPELLS,
    }


# ==================== AUTH ROUTES ====================

@app.route('/')
def index():
    if current_user.is_authenticated:
        player = get_player()
        if player:
            return redirect(url_for('main_menu'))
        return redirect(url_for('create_character'))
    return render_template('index.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm', '')

        if not username or len(username) < 3 or len(username) > 30:
            flash('Username must be 3-30 characters.', 'error')
        elif not password or len(password) < 4:
            flash('Password must be at least 4 characters.', 'error')
        elif password != confirm:
            flash('Passwords do not match.', 'error')
        elif User.query.filter_by(username=username).first():
            flash('Username already taken.', 'error')
        else:
            user = User(username=username)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash('Account created! Now create your character.', 'success')
            return redirect(url_for('create_character'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            user.last_login = datetime.now(timezone.utc)
            db.session.commit()
            login_user(user)

            # Run daily maintenance
            player = get_player()
            if player:
                if game_logic.daily_maintenance(player):
                    db.session.commit()
                    flash('A new day dawns. Your daily actions have been refreshed!', 'info')

            return redirect(url_for('index'))
        flash('Invalid username or password.', 'error')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have left the realm.', 'info')
    return redirect(url_for('index'))


# ==================== CHARACTER CREATION ====================

@app.route('/create', methods=['GET', 'POST'])
@login_required
def create_character():
    if get_player():
        return redirect(url_for('main_menu'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        race = request.form.get('race', '')
        player_class = request.form.get('player_class', '')
        sex = int(request.form.get('sex', 1))

        errors = []
        if not name or len(name) < 2 or len(name) > 30:
            errors.append('Character name must be 2-30 characters.')
        if race not in RACES:
            errors.append('Invalid race.')
        if player_class not in CLASSES:
            errors.append('Invalid class.')
        if sex not in [1, 2]:
            errors.append('Invalid sex selection.')
        if Player.query.filter_by(name=name).first():
            errors.append('That character name is already taken.')

        if errors:
            for e in errors:
                flash(e, 'error')
        else:
            player = Player(user_id=current_user.id)
            game_logic.create_character(player, name, race, player_class, sex)
            db.session.add(player)
            db.session.commit()

            news = NewsEntry(
                player_id=player.id,
                category='social',
                message=f"{name} the {race} {player_class} has entered the realm!"
            )
            db.session.add(news)
            db.session.commit()

            flash(f'Welcome to the realm, {name}!', 'success')
            return redirect(url_for('main_menu'))

    return render_template('create_character.html',
                           race_bonuses=RACE_BONUSES,
                           class_bonuses=CLASS_BONUSES)


# ==================== MAIN GAME ====================

@app.route('/game')
@login_required
def main_menu():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    player.last_played = datetime.now(timezone.utc)
    db.session.commit()

    unread_mail = Mail.query.filter_by(receiver_id=player.id, is_read=False).count()
    recent_news = NewsEntry.query.order_by(NewsEntry.created_at.desc()).limit(5).all()

    return render_template('main_menu.html', unread_mail=unread_mail,
                           recent_news=recent_news)


@app.route('/status')
@login_required
def status():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    equipped = {}
    for slot in EQUIPMENT_SLOTS:
        item_id = getattr(player, f'equipped_{slot}', None)
        if item_id:
            equipped[slot] = db.session.get(Item, item_id)
        else:
            equipped[slot] = None

    xp_next = player.xp_for_next_level()
    return render_template('status.html', equipped=equipped, xp_next=xp_next,
                           LEVEL_XP=LEVEL_XP)


# ==================== DUNGEON ====================

@app.route('/dungeon')
@login_required
def dungeon():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    if player.hp <= 0:
        flash("You are too wounded to enter the dungeon. Rest at the inn first.", 'error')
        return redirect(url_for('main_menu'))

    dungeon_name = GameConfig.get('dungeon_name', 'The Dungeon Complex')
    return render_template('dungeon.html', dungeon_name=dungeon_name)


@app.route('/dungeon/explore', methods=['POST'])
@login_required
def dungeon_explore():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    if player.fights_remaining <= 0:
        flash("You have no dungeon fights remaining today.", 'warning')
        return redirect(url_for('dungeon'))

    if player.hp <= 0:
        flash("You are too wounded to fight.", 'error')
        return redirect(url_for('main_menu'))

    dungeon_level = min(player.level, 30)

    # 30% chance of non-combat event
    if random.randint(1, 100) <= 30:
        event = game_logic.dungeon_event(player, dungeon_level)
        db.session.commit()
        flash(event['message'], 'info')
        return redirect(url_for('dungeon'))

    # Combat encounter
    monster = game_logic.get_dungeon_monster(dungeon_level)
    if not monster:
        flash("The dungeon is eerily empty...", 'info')
        return redirect(url_for('dungeon'))

    player.fights_remaining -= 1
    session['combat_monster'] = monster
    session['combat_log'] = [
        f"You encounter a {monster['name']}!",
        f'"{monster["phrase"]}"' if monster['phrase'] else '',
    ]
    db.session.commit()

    return redirect(url_for('combat'))


@app.route('/combat')
@login_required
def combat():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    monster = session.get('combat_monster')
    if not monster:
        return redirect(url_for('dungeon'))

    combat_log = session.get('combat_log', [])

    known_spells = []
    for sid in player.get_known_spells():
        spell = SPELLS.get(sid)
        if spell:
            known_spells.append({'id': sid, **spell})

    return render_template('combat.html', monster=monster, combat_log=combat_log,
                           known_spells=known_spells)


@app.route('/combat/attack', methods=['POST'])
@login_required
def combat_attack():
    player = get_player()
    monster = session.get('combat_monster')
    if not player or not monster:
        return redirect(url_for('dungeon'))

    log = session.get('combat_log', [])
    messages, result = game_logic.combat_round(player, monster)
    log.extend(messages)

    if result == 'victory':
        reward_msgs = game_logic.process_victory(player, monster)
        log.extend(reward_msgs)
        session.pop('combat_monster', None)
        session['combat_log'] = log
        session['combat_result'] = 'victory'
        db.session.commit()
        return redirect(url_for('combat_result'))

    elif result == 'defeat':
        defeat_msgs = game_logic.process_defeat(player, monster)
        log.extend(defeat_msgs)
        session.pop('combat_monster', None)
        session['combat_log'] = log
        session['combat_result'] = 'defeat'
        db.session.commit()
        return redirect(url_for('combat_result'))

    session['combat_monster'] = monster
    session['combat_log'] = log
    db.session.commit()
    return redirect(url_for('combat'))


@app.route('/combat/spell', methods=['POST'])
@login_required
def combat_spell():
    player = get_player()
    monster = session.get('combat_monster')
    if not player or not monster:
        return redirect(url_for('dungeon'))

    spell_id = int(request.form.get('spell_id', 0))
    log = session.get('combat_log', [])

    success, message, damage = game_logic.cast_spell(player, spell_id, monster)
    log.append(message)

    if success and damage > 0:
        monster['hp'] -= damage
        log.append(f"The spell deals {damage} damage to the {monster['name']}!")

        if monster['hp'] <= 0:
            log.append(f"You have slain the {monster['name']} with magic!")
            reward_msgs = game_logic.process_victory(player, monster)
            log.extend(reward_msgs)
            session.pop('combat_monster', None)
            session['combat_log'] = log
            session['combat_result'] = 'victory'
            db.session.commit()
            return redirect(url_for('combat_result'))

    if success:
        # Monster counter-attacks
        monster_attack = game_logic.calculate_attack(
            monster['strength'], monster['weapon_power'], 0)
        player_def = game_logic.calculate_defense(player.defence, player.armor_power)
        monster_damage = max(1, monster_attack - player_def)
        player.hp -= monster_damage
        log.append(f"The {monster['name']} attacks you for {monster_damage} damage.")

        if player.hp <= 0:
            player.hp = 0
            defeat_msgs = game_logic.process_defeat(player, monster)
            log.extend(defeat_msgs)
            session.pop('combat_monster', None)
            session['combat_log'] = log
            session['combat_result'] = 'defeat'
            db.session.commit()
            return redirect(url_for('combat_result'))

    session['combat_monster'] = monster
    session['combat_log'] = log
    db.session.commit()
    return redirect(url_for('combat'))


@app.route('/combat/heal', methods=['POST'])
@login_required
def combat_heal():
    player = get_player()
    monster = session.get('combat_monster')
    if not player or not monster:
        return redirect(url_for('dungeon'))

    log = session.get('combat_log', [])
    success, msg = game_logic.use_healing_potion(player)
    log.append(msg)

    if success:
        # Monster still attacks
        monster_attack = game_logic.calculate_attack(
            monster['strength'], monster['weapon_power'], 0)
        player_def = game_logic.calculate_defense(player.defence, player.armor_power)
        monster_damage = max(1, monster_attack - player_def)
        player.hp -= monster_damage
        log.append(f"The {monster['name']} attacks you for {monster_damage} damage.")

        if player.hp <= 0:
            player.hp = 0
            defeat_msgs = game_logic.process_defeat(player, monster)
            log.extend(defeat_msgs)
            session.pop('combat_monster', None)
            session['combat_log'] = log
            session['combat_result'] = 'defeat'
            db.session.commit()
            return redirect(url_for('combat_result'))

    session['combat_log'] = log
    db.session.commit()
    return redirect(url_for('combat'))


@app.route('/combat/flee', methods=['POST'])
@login_required
def combat_flee():
    player = get_player()
    monster = session.get('combat_monster')
    if not player or not monster:
        return redirect(url_for('dungeon'))

    flee_chance = 40 + player.agility - monster.get('aggression', 1) * 10
    if random.randint(1, 100) <= flee_chance:
        session.pop('combat_monster', None)
        session.pop('combat_log', None)
        flash("You flee from combat!", 'warning')
        db.session.commit()
        return redirect(url_for('dungeon'))
    else:
        log = session.get('combat_log', [])
        log.append("You failed to escape!")

        # Monster gets a free hit
        monster_attack = game_logic.calculate_attack(
            monster['strength'], monster['weapon_power'], 0)
        player_def = game_logic.calculate_defense(player.defence, player.armor_power)
        monster_damage = max(1, monster_attack - player_def)
        player.hp -= monster_damage
        log.append(f"The {monster['name']} strikes you as you try to flee for {monster_damage} damage!")

        if player.hp <= 0:
            player.hp = 0
            defeat_msgs = game_logic.process_defeat(player, monster)
            log.extend(defeat_msgs)
            session.pop('combat_monster', None)
            session['combat_log'] = log
            session['combat_result'] = 'defeat'
            db.session.commit()
            return redirect(url_for('combat_result'))

        session['combat_log'] = log
        db.session.commit()
        return redirect(url_for('combat'))


@app.route('/combat/result')
@login_required
def combat_result():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    combat_log = session.get('combat_log', [])
    result = session.get('combat_result', 'unknown')
    session.pop('combat_log', None)
    session.pop('combat_result', None)

    return render_template('combat_result.html', combat_log=combat_log, result=result)


# ==================== TOWN LOCATIONS ====================

@app.route('/inn')
@login_required
def inn():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    inn_name = GameConfig.get('inn_name', "The Dragon's Flagon")
    rest_cost = player.level * 5 + 10
    return render_template('inn.html', inn_name=inn_name, rest_cost=rest_cost)


@app.route('/inn/rest', methods=['POST'])
@login_required
def inn_rest():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    success, msg = game_logic.heal_at_inn(player)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('inn'))


@app.route('/bank')
@login_required
def bank():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))
    return render_template('bank.html')


@app.route('/bank/deposit', methods=['POST'])
@login_required
def bank_deposit():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    try:
        amount = int(request.form.get('amount', 0))
    except ValueError:
        flash('Invalid amount.', 'error')
        return redirect(url_for('bank'))

    success, msg = game_logic.bank_deposit(player, amount)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('bank'))


@app.route('/bank/withdraw', methods=['POST'])
@login_required
def bank_withdraw():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    try:
        amount = int(request.form.get('amount', 0))
    except ValueError:
        flash('Invalid amount.', 'error')
        return redirect(url_for('bank'))

    success, msg = game_logic.bank_withdraw(player, amount)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('bank'))


# ==================== SHOPS ====================

@app.route('/shop/weapons')
@login_required
def weapon_shop():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    items = Item.query.filter_by(in_shop=True, item_type='Weapon').order_by(Item.value).all()
    shop_name = GameConfig.get('weapon_shop_name', 'Weapon Shop')
    return render_template('shop.html', items=items, shop_name=shop_name, shop_type='weapons')


@app.route('/shop/armor')
@login_required
def armor_shop():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    armor_types = ['Body', 'Shield', 'Head', 'Arms', 'Hands', 'Legs', 'Feet',
                   'Waist', 'Neck', 'Face', 'Around Body']
    items = Item.query.filter(
        Item.in_shop == True,
        Item.item_type.in_(armor_types)
    ).order_by(Item.item_type, Item.value).all()
    shop_name = GameConfig.get('armor_shop_name', 'Armor Shop')
    return render_template('shop.html', items=items, shop_name=shop_name, shop_type='armor')


@app.route('/shop/magic')
@login_required
def magic_shop():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    # Show items that give mana/wisdom bonuses
    items = Item.query.filter(
        Item.in_shop == True,
        (Item.mana_bonus > 0) | (Item.wisdom_bonus > 0)
    ).order_by(Item.value).all()

    # Spells available to learn
    available_spells = {}
    if player.player_class in SPELLCASTER_CLASSES:
        for sid, spell in SPELLS.items():
            if (player.player_class in spell['classes'] and
                player.level >= spell['min_level'] and
                not player.knows_spell(sid)):
                available_spells[sid] = spell

    shop_name = GameConfig.get('magic_shop_name', 'The Arcane Emporium')
    return render_template('magic_shop.html', items=items, shop_name=shop_name,
                           available_spells=available_spells)


@app.route('/shop/buy/<int:item_id>', methods=['POST'])
@login_required
def buy_item(item_id):
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    success, msg = game_logic.buy_item(player, item_id)
    db.session.commit()
    flash(msg, 'success' if success else 'error')

    # Redirect back to appropriate shop
    item = db.session.get(Item, item_id)
    if item and item.item_type == 'Weapon':
        return redirect(url_for('weapon_shop'))
    return redirect(url_for('armor_shop'))


@app.route('/shop/learn_spell/<int:spell_id>', methods=['POST'])
@login_required
def learn_spell(spell_id):
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    spell = SPELLS.get(spell_id)
    if not spell:
        flash('Unknown spell.', 'error')
        return redirect(url_for('magic_shop'))

    if player.player_class not in spell['classes']:
        flash('Your class cannot learn this spell.', 'error')
        return redirect(url_for('magic_shop'))

    if player.level < spell['min_level']:
        flash(f'You need to be level {spell["min_level"]} to learn this spell.', 'error')
        return redirect(url_for('magic_shop'))

    if player.knows_spell(spell_id):
        flash('You already know this spell.', 'info')
        return redirect(url_for('magic_shop'))

    cost = spell['mana_cost'] * 10
    if player.gold < cost:
        flash(f'Learning this spell costs {cost} gold.', 'error')
        return redirect(url_for('magic_shop'))

    player.gold -= cost
    player.learn_spell(spell_id)
    db.session.commit()
    flash(f'You have learned {spell["name"]}!', 'success')
    return redirect(url_for('magic_shop'))


# ==================== INVENTORY & EQUIPMENT ====================

@app.route('/inventory')
@login_required
def inventory():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    inv_items = InventoryItem.query.filter_by(player_id=player.id).all()
    equipped = {}
    for slot in EQUIPMENT_SLOTS:
        item_id = getattr(player, f'equipped_{slot}', None)
        if item_id:
            equipped[slot] = db.session.get(Item, item_id)
        else:
            equipped[slot] = None

    return render_template('inventory.html', inv_items=inv_items, equipped=equipped,
                           EQUIPMENT_SLOTS=EQUIPMENT_SLOTS)


@app.route('/inventory/equip/<int:inv_item_id>', methods=['POST'])
@login_required
def equip_item(inv_item_id):
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    success, msg = game_logic.equip_item(player, inv_item_id)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('inventory'))


@app.route('/inventory/unequip/<slot>', methods=['POST'])
@login_required
def unequip_item(slot):
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    if slot not in EQUIPMENT_SLOTS:
        flash('Invalid equipment slot.', 'error')
        return redirect(url_for('inventory'))

    success, msg = game_logic.unequip_item(player, slot)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('inventory'))


@app.route('/inventory/sell/<int:inv_item_id>', methods=['POST'])
@login_required
def sell_item(inv_item_id):
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    success, msg = game_logic.sell_item(player, inv_item_id)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('inventory'))


# ==================== LEVEL MASTER ====================

@app.route('/level_master')
@login_required
def level_master():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    master_name = GameConfig.get('level_master_name', 'Gandalf the Trainer')
    can_level = player.can_level_up()
    xp_needed = player.xp_for_next_level()
    return render_template('level_master.html', master_name=master_name,
                           can_level=can_level, xp_needed=xp_needed)


@app.route('/level_master/train', methods=['POST'])
@login_required
def train_level():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    success, msg = game_logic.level_up(player)
    if success:
        news = NewsEntry(
            player_id=player.id,
            category='social',
            message=f"{player.name} has advanced to level {player.level}!"
        )
        db.session.add(news)
    db.session.commit()
    flash(msg, 'success' if success else 'warning')
    return redirect(url_for('level_master'))


# ==================== SOCIAL ====================

@app.route('/rankings')
@login_required
def rankings():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    players = game_logic.get_leaderboard()
    return render_template('rankings.html', players=players)


@app.route('/news')
@login_required
def news():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    page = request.args.get('page', 1, type=int)
    per_page = 20
    news_query = NewsEntry.query.order_by(NewsEntry.created_at.desc())
    total = news_query.count()
    entries = news_query.offset((page - 1) * per_page).limit(per_page).all()
    has_next = (page * per_page) < total
    has_prev = page > 1

    return render_template('news.html', entries=entries, page=page,
                           has_next=has_next, has_prev=has_prev)


@app.route('/mail')
@login_required
def mail_inbox():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    received = Mail.query.filter_by(receiver_id=player.id).order_by(
        Mail.created_at.desc()).limit(50).all()
    sent = Mail.query.filter_by(sender_id=player.id).order_by(
        Mail.created_at.desc()).limit(20).all()

    return render_template('mail.html', received=received, sent=sent)


@app.route('/mail/read/<int:mail_id>')
@login_required
def read_mail(mail_id):
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    m = db.session.get(Mail, mail_id)
    if not m or m.receiver_id != player.id:
        flash('Mail not found.', 'error')
        return redirect(url_for('mail_inbox'))

    m.is_read = True
    db.session.commit()
    return render_template('read_mail.html', mail=m)


@app.route('/mail/send', methods=['POST'])
@login_required
def send_mail():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    receiver_name = request.form.get('receiver', '').strip()
    subject = request.form.get('subject', '').strip()
    message = request.form.get('message', '').strip()

    if not receiver_name or not message:
        flash('Recipient and message are required.', 'error')
        return redirect(url_for('mail_inbox'))

    success, msg = game_logic.send_mail(player, receiver_name, subject, message)
    db.session.commit()
    flash(msg, 'success' if success else 'error')
    return redirect(url_for('mail_inbox'))


@app.route('/players')
@login_required
def player_list():
    player = get_player()
    if not player:
        return redirect(url_for('create_character'))

    players = Player.query.filter_by(is_npc=False).order_by(Player.level.desc()).all()
    return render_template('player_list.html', players=players)


# ==================== API ENDPOINTS (for AJAX) ====================

@app.route('/api/player/stats')
@login_required
def api_player_stats():
    player = get_player()
    if not player:
        return jsonify({'error': 'No character'}), 404

    return jsonify({
        'name': player.name,
        'level': player.level,
        'hp': player.hp,
        'max_hp': player.max_hp,
        'mana': player.mana,
        'max_mana': player.max_mana,
        'gold': player.gold,
        'experience': player.experience,
        'fights_remaining': player.fights_remaining,
    })


# ==================== INIT ====================

def init_db():
    """Initialize the database and seed data."""
    with app.app_context():
        db.create_all()
        seed_all()


if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
