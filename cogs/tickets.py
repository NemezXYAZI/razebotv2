import discord
from discord.ext import commands
from discord import app_commands
from database.connection import Database
from config.config import Config
from datetime import datetime, timezone
import calendar
import asyncio
import io
import logging

logger = logging.getLogger(__name__)

CHANNEL_DELETE_DELAY = 10
RECRUITER_ROLE_ID = 1434268794502779081

# ==================== ХЕЛПЕРЫ ====================

async def get_app_id_by_channel(db: Database, channel_id: int):
    """Получает app_id и discord_id по ID канала"""
    result = await db.fetchone(
        "SELECT app_id, discord_id FROM ticket_channels_v2 WHERE channel_id = %s",
        (channel_id,)
    )
    return result

async def log_ticket_action(db: Database, app_id: int, action: str, user: discord.Member | discord.User):
    """Логирует любое нажатие кнопок внутри тикета"""
    try:
        await db.execute(
            "INSERT INTO ticket_action_logs (app_id, action, discord_id, discord_username) VALUES (%s, %s, %s, %s)",
            (app_id, action, user.id, str(user))
        )
    except Exception as e:
        logger.error(f"Error logging ticket action: {e}")

# ==================== МОДАЛЬНЫЕ ОКНА ДЛЯ ШАГОВ (КЛАН) ====================

class AppStepOneModal(discord.ui.Modal, title="Шаг 1: Основная информация"):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db

    nickname = discord.ui.TextInput(label="Никнейм в игре")
    real_name = discord.ui.TextInput(label="Ваше Имя")
    age = discord.ui.TextInput(label="Ваш Возраст")
    pref_clan = discord.ui.TextInput(label="Предпочитаемый клан (RAZE, PM, SHIZO, WISP)", placeholder="Например: RAZE")
    self_level = discord.ui.TextInput(label="Самооценка игры (S, A, B, C, D, E)", placeholder="Например: A")

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        
        clan_choice = self.pref_clan.value.upper().strip()
        if clan_choice not in ["RAZE", "PM", "SHIZO", "WISP"]:
            clan_choice = "RAZE" # Default fallback
            
        try:
            age_int = int(self.age.value)
        except ValueError:
            age_int = 0

        # Создаем заявку
        app_id = await self.db.execute(
            """INSERT INTO clan_applications (discord_id, discord_username, ticket_type, in_game_nickname, real_name, age, pref_clan, self_level) 
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (interaction.user.id, str(interaction.user), "clan_app", self.nickname.value, self.real_name.value, age_int, clan_choice, self.self_level.value.upper())
        )

        await log_ticket_action(self.db, app_id, "Создал тикет (Шаг 1)", interaction.user)

        guild = interaction.guild
        channel_name = f"ticket-{clan_choice}-{self.nickname.value}"[:100].lower()
        
        category = discord.utils.get(guild.categories, id=Config.TICKET_CATEGORY_ID)
        
        # Полностью независимые настройки (без копирования с категории)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True)
        }
        
        allowed_role_ids = set(Config.ADMIN_ROLE_IDS)
        if hasattr(Config, 'STAFF_ROLE_IDS'):
            allowed_role_ids.update(Config.STAFF_ROLE_IDS)
        allowed_role_ids.add(RECRUITER_ROLE_ID)
        
        for role_id in allowed_role_ids:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_messages=True)
        
        ticket_channel = await guild.create_text_channel(channel_name, category=category, overwrites=overwrites)
        
        await self.db.execute(
            "INSERT INTO ticket_channels_v2 (channel_id, app_id, discord_id, ticket_name) VALUES (%s, %s, %s, %s)",
            (ticket_channel.id, app_id, interaction.user.id, channel_name)
        )

        role_id = getattr(Config, f"{clan_choice}_ROLE_ID", None)
        ping_text = f"<@&{RECRUITER_ROLE_ID}> " + (f"<@&{role_id}>" if role_id else "@everyone")
        
        user_embed = discord.Embed(
            title=f"Заявка #{app_id} | {clan_choice}",
            description=f"Привет, {interaction.user.mention}! Ты прошел Шаг 1.\n\nПожалуйста, заполни оставшиеся этапы с помощью кнопок ниже.\n\n🖼️ **Шаг 4:** Скриншоты снаряжения и табов КВ загрузи просто картинками в этот канал.",
            color=discord.Color.blue()
        )
        await ticket_channel.send(content=f"{interaction.user.mention}", embed=user_embed, view=AppStepsView(self.db))
        
        admin_embed = discord.Embed(
            title="Панель управления тикетом",
            color=discord.Color.dark_gray()
        )
        admin_embed.add_field(name="Заявитель", value=interaction.user.mention, inline=False)
        admin_embed.add_field(name="Клан", value=f"**{clan_choice}**", inline=True)
        admin_embed.add_field(name="Никнейм", value=self.nickname.value, inline=True)
        admin_embed.add_field(name="Имя", value=self.real_name.value, inline=True)
        admin_embed.add_field(name="Возраст", value=str(age_int), inline=True)
        admin_embed.add_field(name="Уровень игры", value=self.self_level.value.upper(), inline=True)
        
        await ticket_channel.send(content=f"{ping_text} Новая заявка!", embed=admin_embed, view=AdminTicketView(self.db))

        await interaction.followup.send(f"✅ Тикет создан! Перейди в канал: {ticket_channel.mention}", ephemeral=True)

class AppStepTwoModal(discord.ui.Modal, title="Шаг 2: Игровой опыт"):
    def __init__(self, db: Database, app_id: int):
        super().__init__()
        self.db = db
        self.app_id = app_id

    kd = discord.ui.TextInput(label="КД опен-сессии (например: 1.5 / 1.2)")
    timezone = discord.ui.TextInput(label="Ваш часовой пояс (от МСК)")
    prev_clans = discord.ui.TextInput(label="Кланы в которых состояли", style=discord.TextStyle.long, required=False)
    source = discord.ui.TextInput(label="Как вы узнали о нас?")
    about = discord.ui.TextInput(label="Кратко о себе", style=discord.TextStyle.long)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await log_ticket_action(self.db, self.app_id, "Заполнен Шаг 2", interaction.user)
        
        await self.db.execute(
            """UPDATE clan_applications SET kd_ratio=%s, timezone=%s, prev_clans=%s, referral_source=%s, about_self=%s WHERE id=%s""",
            (self.kd.value, self.timezone.value, self.prev_clans.value, self.source.value, self.about.value, self.app_id)
        )
        
        embed = discord.Embed(title="✅ Шаг 2 заполнен", color=discord.Color.green())
        embed.add_field(name="КД опен-сессии", value=self.kd.value, inline=False)
        embed.add_field(name="Часовой пояс", value=self.timezone.value, inline=False)
        if self.prev_clans.value:
            embed.add_field(name="Кланы в которых состояли", value=self.prev_clans.value, inline=False)
        embed.add_field(name="Как вы узнали о нас?", value=self.source.value, inline=False)
        embed.add_field(name="Кратко о себе", value=self.about.value, inline=False)
        await interaction.channel.send(embed=embed)
        
        await interaction.followup.send("✅ Шаг 2 успешно сохранен! Переходите к Шагу 3.", ephemeral=True)

class AppStepThreeModal(discord.ui.Modal, title="Шаг 3: Ожидания и цели"):
    def __init__(self, db: Database, app_id: int):
        super().__init__()
        self.db = db
        self.app_id = app_id

    why_us = discord.ui.TextInput(label="Почему мы должны взять именно вас?", style=discord.TextStyle.long, max_length=1000)
    ideal_cw = discord.ui.TextInput(label="Как представляете идеальную отыгровку КВ?", style=discord.TextStyle.long, max_length=1000)
    expected_results = discord.ui.TextInput(label="Каких результатов ждете от клана?", style=discord.TextStyle.short, max_length=500)
    readiness = discord.ui.TextInput(label="Готовы ли вы развиваться?", style=discord.TextStyle.short, max_length=200)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await log_ticket_action(self.db, self.app_id, "Заполнен Шаг 3", interaction.user)
        
        await self.db.execute(
            """UPDATE clan_applications SET why_us=%s, ideal_cw=%s, expected_results=%s, readiness=%s WHERE id=%s""",
            (self.why_us.value, self.ideal_cw.value, self.expected_results.value, self.readiness.value, self.app_id)
        )
        
        embed = discord.Embed(title="✅ Шаг 3 заполнен", color=discord.Color.green())
        embed.add_field(name="Почему мы должны взять именно вас?", value=self.why_us.value, inline=False)
        embed.add_field(name="Как представляете идеальную отыгровку КВ?", value=self.ideal_cw.value, inline=False)
        embed.add_field(name="Каких результатов ждете от клана?", value=self.expected_results.value, inline=False)
        embed.add_field(name="Готовы ли вы развиваться?", value=self.readiness.value, inline=False)
        await interaction.channel.send(embed=embed)
        
        await interaction.followup.send("✅ Шаг 3 успешно сохранен!", ephemeral=True)


# ==================== МОДАЛЬНЫЕ ОКНА ДЛЯ АЛЬЯНСОВ И СОЮЗОВ ====================

class AllianceStepOneModal(discord.ui.Modal, title="Сотрудничество: Шаг 1"):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db

    nickname = discord.ui.TextInput(label="Ваш никнейм")
    real_name = discord.ui.TextInput(label="Имя")
    age = discord.ui.TextInput(label="Возраст")
    clan_name = discord.ui.TextInput(label="Название вашего клана")
    clan_role = discord.ui.TextInput(label="Ваша роль в клане")

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        age_int = int(self.age.value) if self.age.value.isdigit() else 0
        
        app_id = await self.db.execute(
            """INSERT INTO clan_applications (discord_id, discord_username, ticket_type, in_game_nickname, real_name, age, clan_name, clan_role) 
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (interaction.user.id, str(interaction.user), "alliance_offer", self.nickname.value, self.real_name.value, age_int, self.clan_name.value, self.clan_role.value)
        )

        await log_ticket_action(self.db, app_id, "Создал тикет сотрудничества (Шаг 1)", interaction.user)

        guild = interaction.guild
        channel_name = f"alliance-{self.clan_name.value}"[:100].lower().replace(" ", "-")
        
        category = discord.utils.get(guild.categories, id=Config.TICKET_CATEGORY_ID)
        
        # Полностью независимые настройки
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True)
        }
        
        allowed_role_ids = set(Config.ADMIN_ROLE_IDS)
        if hasattr(Config, 'STAFF_ROLE_IDS'):
            allowed_role_ids.update(Config.STAFF_ROLE_IDS)
        allowed_role_ids.add(RECRUITER_ROLE_ID)
        
        for role_id in allowed_role_ids:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_messages=True)
        
        ticket_channel = await guild.create_text_channel(channel_name, category=category, overwrites=overwrites)
        
        await self.db.execute(
            "INSERT INTO ticket_channels_v2 (channel_id, app_id, discord_id, ticket_name) VALUES (%s, %s, %s, %s)",
            (ticket_channel.id, app_id, interaction.user.id, channel_name)
        )

        user_embed = discord.Embed(
            title=f"Сотрудничество #{app_id}",
            description=f"Привет, {interaction.user.mention}! Ты прошел Шаг 1.\n\nПожалуйста, заполни Шаг 2 с помощью кнопки ниже, чтобы описать суть предложения.",
            color=discord.Color.green()
        )
        await ticket_channel.send(content=f"{interaction.user.mention}", embed=user_embed, view=AllianceStepsView(self.db))
        
        admin_embed = discord.Embed(
            title="Новое предложение о сотрудничестве (Шаг 1)",
            color=discord.Color.dark_gray()
        )
        admin_embed.add_field(name="Заявитель", value=interaction.user.mention, inline=False)
        admin_embed.add_field(name="Никнейм", value=self.nickname.value, inline=True)
        admin_embed.add_field(name="Имя", value=self.real_name.value, inline=True)
        admin_embed.add_field(name="Возраст", value=str(age_int), inline=True)
        admin_embed.add_field(name="Клан", value=self.clan_name.value, inline=True)
        admin_embed.add_field(name="Роль в клане", value=self.clan_role.value, inline=True)
        
        await ticket_channel.send(content="@everyone", embed=admin_embed, view=GenericAdminView(self.db))

        await interaction.followup.send(f"✅ Тикет создан! Перейди в канал: {ticket_channel.mention}", ephemeral=True)


class AllianceStepTwoModal(discord.ui.Modal, title="Сотрудничество: Шаг 2"):
    def __init__(self, db: Database, app_id: int):
        super().__init__()
        self.db = db
        self.app_id = app_id

    topic = discord.ui.TextInput(label="Тема предложения", max_length=150)
    message = discord.ui.TextInput(label="Сообщение", style=discord.TextStyle.long, max_length=1500)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        combined_details = f"**Тема:** {self.topic.value}\n**Сообщение:**\n{self.message.value}"
        
        await self.db.execute(
            "UPDATE clan_applications SET details=%s WHERE id=%s",
            (combined_details, self.app_id)
        )
        await log_ticket_action(self.db, self.app_id, "Заполнен Шаг 2 (Сотрудничество)", interaction.user)
        
        embed = discord.Embed(title="✅ Шаг 2 заполнен (Сотрудничество)", color=discord.Color.green())
        embed.add_field(name="Тема предложения", value=self.topic.value, inline=False)
        embed.add_field(name="Сообщение", value=self.message.value, inline=False)
        await interaction.channel.send(embed=embed)
        
        await interaction.followup.send("✅ Шаг 2 успешно сохранен! Ожидайте ответа.", ephemeral=True)


class AllyRoleModal(discord.ui.Modal, title="Получение роли союза"):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db

    nickname = discord.ui.TextInput(label="Ваш никнейм")
    real_name = discord.ui.TextInput(label="Имя")
    age = discord.ui.TextInput(label="Возраст")
    clan_name = discord.ui.TextInput(label="Название вашего клана")
    message = discord.ui.TextInput(label="Сообщение", style=discord.TextStyle.long, required=False)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        age_int = int(self.age.value) if self.age.value.isdigit() else 0
        
        app_id = await self.db.execute(
            """INSERT INTO clan_applications (discord_id, discord_username, ticket_type, in_game_nickname, real_name, age, clan_name, details) 
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (interaction.user.id, str(interaction.user), "ally_role", self.nickname.value, self.real_name.value, age_int, self.clan_name.value, self.message.value)
        )

        await log_ticket_action(self.db, app_id, "Создал тикет роли союза", interaction.user)

        guild = interaction.guild
        channel_name = f"ally-{self.clan_name.value}"[:100].lower().replace(" ", "-")
        
        category = discord.utils.get(guild.categories, id=Config.TICKET_CATEGORY_ID)
        
        # Полностью независимые настройки
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True)
        }
        
        allowed_role_ids = set(Config.ADMIN_ROLE_IDS)
        if hasattr(Config, 'STAFF_ROLE_IDS'):
            allowed_role_ids.update(Config.STAFF_ROLE_IDS)
        allowed_role_ids.add(RECRUITER_ROLE_ID)
        
        for role_id in allowed_role_ids:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_messages=True)
        
        ticket_channel = await guild.create_text_channel(channel_name, category=category, overwrites=overwrites)
        
        await self.db.execute(
            "INSERT INTO ticket_channels_v2 (channel_id, app_id, discord_id, ticket_name) VALUES (%s, %s, %s, %s)",
            (ticket_channel.id, app_id, interaction.user.id, channel_name)
        )

        user_embed = discord.Embed(
            title=f"Запрос роли союза #{app_id}",
            description=f"Привет, {interaction.user.mention}! Твоя заявка на получение роли успешно создана. Ожидай ответа администрации.",
            color=discord.Color.gold()
        )
        await ticket_channel.send(content=f"{interaction.user.mention}", embed=user_embed)
        
        admin_embed = discord.Embed(
            title="Новый запрос на роль союза",
            color=discord.Color.dark_gray()
        )
        admin_embed.add_field(name="Заявитель", value=interaction.user.mention, inline=False)
        admin_embed.add_field(name="Никнейм", value=self.nickname.value, inline=True)
        admin_embed.add_field(name="Имя", value=self.real_name.value, inline=True)
        admin_embed.add_field(name="Возраст", value=str(age_int), inline=True)
        admin_embed.add_field(name="Клан", value=self.clan_name.value, inline=True)
        if self.message.value:
            admin_embed.add_field(name="Сообщение", value=self.message.value, inline=False)
            
        await ticket_channel.send(content="@everyone", embed=admin_embed, view=GenericAdminView(self.db))

        await interaction.followup.send(f"✅ Тикет создан! Перейди в канал: {ticket_channel.mention}", ephemeral=True)


# ==================== VIEWS (КНОПКИ) ====================

class AppStepsView(discord.ui.View):
    """Кнопки для заявителя (stateless)"""
    def __init__(self, db: Database):
        super().__init__(timeout=None)
        self.db = db

    @discord.ui.button(label="Заполнить Шаг 2", style=discord.ButtonStyle.primary, custom_id="app_step_two")
    async def step_two_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if not data or interaction.user.id != data['discord_id']:
            return await interaction.response.send_message("❌ Это не ваш тикет!", ephemeral=True)
        await interaction.response.send_modal(AppStepTwoModal(self.db, data['app_id']))

    @discord.ui.button(label="Заполнить Шаг 3", style=discord.ButtonStyle.primary, custom_id="app_step_three")
    async def step_three_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if not data or interaction.user.id != data['discord_id']:
            return await interaction.response.send_message("❌ Это не ваш тикет!", ephemeral=True)
        await interaction.response.send_modal(AppStepThreeModal(self.db, data['app_id']))


class AllianceStepsView(discord.ui.View):
    """Кнопки для сотрудничества (stateless)"""
    def __init__(self, db: Database):
        super().__init__(timeout=None)
        self.db = db

    @discord.ui.button(label="Заполнить Шаг 2", style=discord.ButtonStyle.primary, custom_id="alliance_step_two_btn")
    async def step_two_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if not data or interaction.user.id != data['discord_id']:
            return await interaction.response.send_message("❌ Это не ваш тикет!", ephemeral=True)
        await interaction.response.send_modal(AllianceStepTwoModal(self.db, data['app_id']))


class GenericAdminView(discord.ui.View):
    """Кнопки управления для администрации (без кланов)"""
    def __init__(self, db: Database):
        super().__init__(timeout=None)
        self.db = db

    async def _check_admin(self, interaction: discord.Interaction) -> bool:
        if not any(role.id in Config.ADMIN_ROLE_IDS for role in interaction.user.roles):
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="❌ Отказ", style=discord.ButtonStyle.red, custom_id="generic_admin_deny")
    async def deny_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_admin(interaction): return
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if data:
            await log_ticket_action(self.db, data['app_id'], "Нажал 'Отказ' (Generic)", interaction.user)
            await interaction.response.send_modal(DenialModal(self.db, data['app_id'], data['discord_id']))

    @discord.ui.button(label="🔒 Закрыть", style=discord.ButtonStyle.gray, custom_id="generic_admin_close")
    async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_admin(interaction): return
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if data:
            await log_ticket_action(self.db, data['app_id'], "Нажал 'Закрыть' (Generic)", interaction.user)
            await interaction.response.send_modal(CloseTicketModal(self.db, data['app_id']))


class AdminTicketView(discord.ui.View):
    """Кнопки управления для администрации (stateless)"""
    def __init__(self, db: Database):
        super().__init__(timeout=None)
        self.db = db

    async def _check_admin(self, interaction: discord.Interaction) -> bool:
        if not any(role.id in Config.ADMIN_ROLE_IDS for role in interaction.user.roles):
            await interaction.response.send_message("❌ У вас нет прав!", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="RAZE", style=discord.ButtonStyle.green, custom_id="admin_raze")
    async def raze_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_accept(interaction, "RAZE")

    @discord.ui.button(label="PM", style=discord.ButtonStyle.blurple, custom_id="admin_pm")
    async def pm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_accept(interaction, "PM")

    @discord.ui.button(label="SHIZO", style=discord.ButtonStyle.gray, custom_id="admin_shizo")
    async def shizo_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_accept(interaction, "SHIZO")

    @discord.ui.button(label="WISP", style=discord.ButtonStyle.red, custom_id="admin_wisp")
    async def wisp_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_accept(interaction, "WISP")

    @discord.ui.button(label="❌ Отказ", style=discord.ButtonStyle.red, custom_id="admin_deny", row=1)
    async def deny_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_admin(interaction): return
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if data:
            await log_ticket_action(self.db, data['app_id'], "Нажал 'Отказ'", interaction.user)
            await interaction.response.send_modal(DenialModal(self.db, data['app_id'], data['discord_id']))

    @discord.ui.button(label="🔒 Закрыть", style=discord.ButtonStyle.gray, custom_id="admin_close", row=1)
    async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self._check_admin(interaction): return
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if data:
            await log_ticket_action(self.db, data['app_id'], "Нажал 'Закрыть'", interaction.user)
            await interaction.response.send_modal(CloseTicketModal(self.db, data['app_id']))

    async def process_accept(self, interaction: discord.Interaction, clan_name: str):
        if not await self._check_admin(interaction): return
        await interaction.response.defer()
        
        data = await get_app_id_by_channel(self.db, interaction.channel.id)
        if not data: return
        
        app_id = data['app_id']
        applicant_id = data['discord_id']
        
        await log_ticket_action(self.db, app_id, f"Выдал роль {clan_name}", interaction.user)
        
        result = await self.db.fetchone("SELECT in_game_nickname FROM clan_applications WHERE id=%s", (app_id,))
        nickname = result['in_game_nickname'] if result else "unknown"
        new_channel_name = f"ticket-{clan_name.lower()}-{nickname.lower()}"[:100]
        
        try:
            await interaction.channel.edit(name=new_channel_name)
            await self.db.execute("UPDATE ticket_channels_v2 SET ticket_name=%s WHERE channel_id=%s", (new_channel_name, interaction.channel.id))
        except discord.HTTPException as e:
            logger.warning(f"Не удалось переименовать канал: {e}")
        
        member = interaction.guild.get_member(applicant_id)
        if member:
            role_id = getattr(Config, f"{clan_name}_ROLE_ID", None)
            if role_id:
                role = interaction.guild.get_role(role_id)
                if role:
                    await member.add_roles(role, reason=f"Принят в {clan_name}")
                    await interaction.channel.send(f"🎉 {member.mention} принят в клан **{clan_name}**!")
        
        await self.db.execute("UPDATE clan_applications SET status=%s, resolved_by=%s WHERE id=%s", (clan_name, interaction.user.id, app_id))


# ==================== МОДАЛЬНЫЕ ОКНА ЗАКРЫТИЯ ====================

class DenialModal(discord.ui.Modal, title="Отказ по заявке"):
    def __init__(self, db: Database, app_id: int, applicant_id: int):
        super().__init__()
        self.db = db
        self.app_id = app_id
        self.applicant_id = applicant_id

    reason = discord.ui.TextInput(label="Причина отказа", style=discord.TextStyle.long)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.send_message("Обработка отказа и создание логов...", ephemeral=True)
        await log_ticket_action(self.db, self.app_id, f"Указана причина отказа: {self.reason.value}", interaction.user)
        
        await self.db.execute(
            "UPDATE clan_applications SET status='Denied', closed_by=%s, denial_reason=%s, closed_at=NOW() WHERE id=%s",
            (interaction.user.id, self.reason.value, self.app_id)
        )
        
        applicant = interaction.client.get_user(self.applicant_id)
        if applicant:
            try:
                embed = discord.Embed(title="❌ Ваша заявка отклонена", description=f"Причина: {self.reason.value}", color=discord.Color.red())
                await applicant.send(embed=embed)
            except discord.Forbidden:
                pass
                
        tickets_cog = interaction.client.get_cog("Tickets")
        if tickets_cog:
            await tickets_cog.close_and_transcript(interaction, self.app_id, "Denied")


class CloseTicketModal(discord.ui.Modal, title="Закрытие тикета"):
    def __init__(self, db: Database, app_id: int):
        super().__init__()
        self.db = db
        self.app_id = app_id

    reason = discord.ui.TextInput(label="Причина закрытия", style=discord.TextStyle.long)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.send_message("Закрытие тикета и генерация транскрипта...", ephemeral=True)
        await log_ticket_action(self.db, self.app_id, f"Закрыл тикет: {self.reason.value}", interaction.user)
        
        await self.db.execute(
            "UPDATE clan_applications SET status='Closed', closed_by=%s, close_reason=%s, closed_at=NOW() WHERE id=%s",
            (interaction.user.id, self.reason.value, self.app_id)
        )
        
        tickets_cog = interaction.client.get_cog("Tickets")
        if tickets_cog:
            await tickets_cog.close_and_transcript(interaction, self.app_id, "Closed")


# ==================== ВЫБОР ТИПА (Шаг 0) ====================

class StepOneSelectView(discord.ui.View):
    def __init__(self, db: Database):
        super().__init__(timeout=300)
        self.db = db

    @discord.ui.select(
        placeholder="Выберите тип обращения...",
        options=[
            discord.SelectOption(label="Подача заявки в клан", value="clan_app", emoji="📝"),
            discord.SelectOption(label="Предложение о сотрудничестве", value="alliance_offer", emoji="🤝"),
            discord.SelectOption(label="Тикет для получения роли", value="ally_role", emoji="🏷️")
        ]
    )
    async def select_callback(self, interaction: discord.Interaction, select: discord.ui.Select):
        if select.values[0] == "clan_app":
            await interaction.response.send_modal(AppStepOneModal(self.db))
        elif select.values[0] == "alliance_offer":
            await interaction.response.send_modal(AllianceStepOneModal(self.db))
        elif select.values[0] == "ally_role":
            await interaction.response.send_modal(AllyRoleModal(self.db))


class UnifiedTicketView(discord.ui.View):
    def __init__(self, db: Database):
        super().__init__(timeout=None)
        self.db = db
    
    @discord.ui.button(label="Создать тикет", style=discord.ButtonStyle.green, emoji="🎫", custom_id="unified_create_ticket_v2")
    async def create_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Выберите тип тикета:", view=StepOneSelectView(self.db), ephemeral=True)


# ==================== MAIN COG ====================

class Tickets(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db

    async def setup_persistent_views(self):
        self.bot.add_view(UnifiedTicketView(self.db))
        self.bot.add_view(AppStepsView(self.db))
        self.bot.add_view(AdminTicketView(self.db))
        self.bot.add_view(AllianceStepsView(self.db))
        self.bot.add_view(GenericAdminView(self.db))
        logger.info("✅ Persistent ticket views registered!")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Слушатель для перехвата скриншотов в тикетах"""
        if message.author.bot or not message.attachments:
            return
            
        if not (message.channel.name.startswith("ticket-") or 
                message.channel.name.startswith("alliance-") or 
                message.channel.name.startswith("ally-")):
            return
            
        data = await get_app_id_by_channel(self.db, message.channel.id)
        if not data:
            return
            
        app_id = data['app_id']
        saved_count = 0
        
        for attachment in message.attachments:
            if attachment.content_type and attachment.content_type.startswith('image/'):
                await self.db.execute(
                    "INSERT INTO ticket_screenshots (ticket_id, discord_id, discord_username, image_url) VALUES (%s, %s, %s, %s)",
                    (app_id, message.author.id, str(message.author), attachment.url)
                )
                saved_count += 1
                
        if saved_count > 0:
            await log_ticket_action(self.db, app_id, f"Загрузил {saved_count} скриншот(ов)", message.author)
            await message.add_reaction("📸")

    async def close_and_transcript(self, interaction: discord.Interaction, app_id: int, status: str):
        """Собирает все сообщения, сохраняет лог и удаляет канал"""
        channel = interaction.channel
        
        messages = []
        async for msg in channel.history(limit=500, oldest_first=True):
            attachments = [a.url for a in msg.attachments]
            messages.append(f"[{msg.created_at.strftime('%Y-%m-%d %H:%M')}] {msg.author}: {msg.content} {attachments if attachments else ''}")
            
        transcript = "\n".join(messages)
        
        log_channel = self.bot.get_channel(Config.TICKET_LOGS_CHANNEL_ID)
        if log_channel:
            file = discord.File(io.BytesIO(transcript.encode('utf-8')), filename=f"transcript-{app_id}.txt")
            embed = discord.Embed(title=f"Транскрипт тикета #{app_id}", color=discord.Color.dark_gray())
            embed.add_field(name="Статус", value=status)
            await log_channel.send(embed=embed, file=file)
            
        await asyncio.sleep(CHANNEL_DELETE_DELAY)
        try:
            await channel.delete()
        except Exception:
            pass

    @app_commands.command(name="ticket", description="🎫 Настройка тикетов")
    @app_commands.describe(action="Действие")
    async def ticket(self, interaction: discord.Interaction, action: str):
        if action == "setup_message":
            await interaction.response.defer(ephemeral=True)
            
            embed = discord.Embed(
                title="📋 Форма запроса блока Рейз",
                description="Выберите тип обращения из списка ниже:",
                color=discord.Color.blue()
            )
            embed.add_field(
                name="📝 Анкета для поступления в клан",
                value="Для тех, кто хочет вступить в один из наших кланов",
                inline=False
            )
            embed.add_field(
                name="🤝 Предложение о сотрудничестве",
                value="Для лидеров других кланов",
                inline=False
            )
            embed.add_field(
                name="🏷️ Получение роли (для союзных тегов)",
                value="Для получения роли союзника",
                inline=False
            )
            
            channel = interaction.channel
            if Config.TICKET_CHANNEL_ID:
                cfg_channel = self.bot.get_channel(Config.TICKET_CHANNEL_ID)
                if cfg_channel:
                    channel = cfg_channel

            await channel.send(embed=embed, view=UnifiedTicketView(self.db))
            await interaction.followup.send("✅ Сообщение с кнопкой успешно отправлено!", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Неверное действие!", ephemeral=True)
    
    @ticket.autocomplete('action')
    async def ticket_action_autocomplete(self, interaction: discord.Interaction, current: str):
        choices = [
            app_commands.Choice(name="🎫 Настроить сообщение с кнопкой", value="setup_message")
        ]
        return [c for c in choices if current.lower() in c.name.lower()]

    @app_commands.command(name="migrate_db", description="🔄 Перенести старі заявки в нову базу даних")
    @app_commands.checks.has_permissions(administrator=True)
    async def migrate_db(self, interaction: discord.Interaction):
        """Единоразвый перенос заявок из старой таблицы в новую"""
        await interaction.response.defer(ephemeral=True)
        try:
            old_apps = await self.db.fetchall("SELECT * FROM applications")
            count = 0
            for app in old_apps:
                await self.db.execute("""
                    INSERT IGNORE INTO clan_applications 
                    (id, discord_id, discord_username, ticket_type, status, in_game_nickname, real_name, age, kd_ratio, timezone, referral_source, details, denial_reason, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    app['id'], app['discord_id'], app['discord_username'], 'clan_app', 
                    app['status'], app['in_game_nickname'], app['real_name'], app['age'], 
                    app['kd_ratio'], app['timezone'], app['referral_source'], 
                    app['combined_details'], app['denial_reason'], app['created_at']
                ))
                count += 1
            await interaction.followup.send(f"✅ Успішно перенесено {count} записів зі старої БД у нову!", ephemeral=True)
        except Exception as e:
            logger.error(f"Migration error: {e}")
            await interaction.followup.send(f"❌ Помилка міграції: {str(e)}", ephemeral=True)

    @app_commands.command(name="ticket_stats", description="📊 Аналитика тикетов за период")
    @app_commands.describe(start_date="Начало (DD.MM.YYYY)", end_date="Конец (DD.MM.YYYY)")
    async def ticket_stats(self, interaction: discord.Interaction, start_date: str = None, end_date: str = None):
        """Аналитика по тикетам"""
        now = datetime.now()
        
        if not start_date:
            start_date = f"01.{now.strftime('%m.%Y')}"
        if not end_date:
            last_day = calendar.monthrange(now.year, now.month)[1]
            end_date = f"{last_day}.{now.strftime('%m.%Y')}"
            
        try:
            dt_start = datetime.strptime(start_date, "%d.%m.%Y").strftime("%Y-%m-%d 00:00:00")
            dt_end = datetime.strptime(end_date, "%d.%m.%Y").strftime("%Y-%m-%d 23:59:59")
        except ValueError:
            return await interaction.response.send_message("❌ Неверный формат даты! Используйте DD.MM.YYYY", ephemeral=True)
            
        await interaction.response.defer()
        
        query = """
            SELECT pref_clan, status, COUNT(*) as count 
            FROM clan_applications 
            WHERE created_at BETWEEN %s AND %s 
            GROUP BY pref_clan, status
        """
        results = await self.db.fetchall(query, (dt_start, dt_end))
        
        embed = discord.Embed(
            title=f"📊 Аналитика тикетов",
            description=f"Период: **{start_date}** - **{end_date}**",
            color=discord.Color.blue()
        )
        
        stats = {}
        total = 0
        for r in results:
            clan = r['pref_clan'] or "Без клана"
            status = r['status']
            count = r['count']
            if clan not in stats: stats[clan] = []
            stats[clan].append(f"{status}: {count}")
            total += count
            
        for clan, lines in stats.items():
            embed.add_field(name=f"Клан: {clan}", value="\n".join(lines), inline=False)
            
        embed.set_footer(text=f"Всего заявок за период: {total}")
        await interaction.followup.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))
    cog = bot.get_cog("Tickets")
    if cog:
        await cog.setup_persistent_views()