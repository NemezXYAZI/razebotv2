import discord
from discord.ext import commands
from discord import app_commands
from database.connection import Database
from config.config import Config
from datetime import datetime, timezone
import asyncio
import logging

logger = logging.getLogger(__name__)


# ----------  MODALS  ----------
class EventCreationModal(discord.ui.Modal, title="Создание события"):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self._reattached = False  # флаг для on_ready

    name = discord.ui.TextInput(
        label="Название события",
        placeholder="Пример: Gartic Phone",
        required=True,
        max_length=100
    )

    max_participants = discord.ui.TextInput(
        label="Максимальное количество участников",
        placeholder="Пример: 10",
        required=True,
        max_length=10
    )

    description = discord.ui.TextInput(
        label="Описание события",
        placeholder="Опишите детали события...",
        required=True,
        style=discord.TextStyle.long,
        max_length=1000
    )

    event_date = discord.ui.TextInput(
        label="Дата и время проведения",
        placeholder="Пример: 25.01.2026 20:00 МСК",
        required=True,
        max_length=50
    )

    # ----------  on_ready + reattach  ----------
    @commands.Cog.listener()
    async def on_ready(self):
        if self._reattached:
            return
        await asyncio.sleep(3)
        events_cog = self.client.get_cog("Events")
        if events_cog:
            await events_cog.reattach_event_views()
        self._reattached = True

    async def reattach_event_views(self):
        """Переподключаем view к сообщениям за сегодня."""
        rows = await self.db.fetchall(
            "SELECT id, message_id, channel_id "
            "FROM events "
            "WHERE status = 'active' AND message_id IS NOT NULL"
        )
        for r in rows:
            channel = self.bot.get_channel(r['channel_id'])
            if not channel:
                continue
            try:
                msg = await channel.fetch_message(r['message_id'])
                view = EventParticipateView(r['id'], self.db)
                self.bot.add_view(view, message_id=msg.id)
                logger.info(f"Re-attached view for event {r['id']}")
            except discord.NotFound:
                logger.warning(f"Event msg {r['message_id']} gone")
            except Exception as e:
                logger.error(f"Re-attach event {r['id']}: {e}")

    async def on_submit(self, interaction: discord.Interaction):
        try:
            if not self.max_participants.value.isdigit():
                await interaction.response.send_message("❌ Кол-во участников – число!", ephemeral=True)
                return

            max_part = int(self.max_participants.value)
            if max_part < 1 or max_part > 1000:
                await interaction.response.send_message("❌ От 1 до 1000 участников!", ephemeral=True)
                return

            query = """
            INSERT INTO events (name, description, max_participants, event_date,
                                created_by_discord_id, status)
            VALUES (%s, %s, %s, %s, %s, 'active')
            """
            params = (self.name.value, self.description.value, max_part,
                      self.event_date.value, interaction.user.id)
            event_id = await self.db.execute(query, params)

            await interaction.response.send_message(f"✅ Событие создано! ID: {event_id}", ephemeral=True)

            # публикуем
            events_cog = interaction.client.get_cog("Events")
            if events_cog:
                await events_cog.publish_event(interaction, event_id)

        except Exception as e:
            logger.error(f"EventCreationModal error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  VIEW  ----------
class EventParticipateView(discord.ui.View):
    def __init__(self, event_id: int, db: Database):
        super().__init__(timeout=None)
        self.event_id = event_id
        self.db   = db

    @discord.ui.button(label="Приду", emoji="✅", style=discord.ButtonStyle.green,
                       custom_id="event_will_come")
    async def participate_button(self, interaction: discord.Interaction, _):
        try:
            check = await self.db.fetchone(
                "SELECT max_participants, "
                "(SELECT COUNT(*) FROM event_participants WHERE event_id = %s) as cnt "
                "FROM events WHERE id = %s",
                (self.event_id, self.event_id)
            )
            if not check:
                await interaction.response.send_message("❌ Событие не найдено!", ephemeral=True)
                return
            if check['cnt'] >= check['max_participants']:
                await interaction.response.send_message("❌ Места закончились!", ephemeral=True)
                return

            await self.db.execute(
                "INSERT INTO event_participants (event_id, discord_id, discord_username, participated) "
                "VALUES (%s, %s, %s, TRUE) "
                "ON DUPLICATE KEY UPDATE participated = TRUE",
                (self.event_id, interaction.user.id, str(interaction.user))
            )
            await interaction.response.send_message("✅ Вы записались на событие!", ephemeral=True)

            # обновляем счётчик
            events_cog = interaction.client.get_cog("Events")
            if events_cog:
                await events_cog.update_event_message(interaction, self.event_id)

        except Exception as e:
            logger.error(f"Participate button error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  COMPLETE MODAL  ----------
class EventCompleteModal(discord.ui.Modal, title="Завершение события"):
    def __init__(self, event_id: int, db: Database):
        super().__init__()
        self.event_id = event_id
        self.db   = db

    points = discord.ui.TextInput(
        label="Очки для участников",
        placeholder="Пример: 100",
        required=True,
        max_length=10
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            if not self.points.value.isdigit():
                await interaction.response.send_message("❌ Число от 1 до 10000!", ephemeral=True)
                return

            points = int(self.points.value)
            if points < 1 or points > 10000:
                await interaction.response.send_message("❌ От 1 до 10000!", ephemeral=True)
                return

            participants = await self.db.fetchall(
                "SELECT discord_id FROM event_participants "
                "WHERE event_id = %s AND participated = TRUE",
                (self.event_id,)
            )
            if not participants:
                await interaction.response.send_message("❌ Нет участников!", ephemeral=True)
                return

            # начисляем всем
            for p in participants:
                await self.db.execute(
                    "INSERT INTO activity_points (discord_id, points) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE points = points + %s",
                    (p['discord_id'], points, points)
                )

            await self.db.execute(
                "UPDATE events SET status = 'completed', completed_by_discord_id = %s WHERE id = %s",
                (interaction.user.id, self.event_id)
            )

            await interaction.response.send_message(
                f"✅ Событие завершено! {len(participants)} чел. получили по {points} очков.",
                ephemeral=True
            )

            # обновляем embed
            events_cog = interaction.client.get_cog("Events")
            if events_cog:
                await events_cog.update_event_message_completed(interaction, self.event_id)

            # ------ синхронизация с Google-таблицей ------
            sheets = self.bot.get_cog("Sheets")
            if sheets:
                await sheets.update_event_sheet()          # ваш метод экспорта
                await sheets.update_event_shop_sheet()     # если товары тоже в эту таблицу

        except Exception as e:
            logger.error(f"EventCompleteModal error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  STAFF +/- POINTS  ----------
class PointsManagementModal(discord.ui.Modal, title="Изменение очков"):
    def __init__(self, target: discord.Member, add: bool, db: Database):
        super().__init__()
        self.target = target
        self.add    = add
        self.db     = db

    amount = discord.ui.TextInput(
        label="Количество очков",
        placeholder="1-10000",
        required=True,
        max_length=5
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            if not self.amount.value.isdigit():
                await interaction.response.send_message("❌ Число!", ephemeral=True)
                return
            amt = int(self.amount.value)
            if amt < 1 or amt > 10000:
                await interaction.response.send_message("❌ 1-10000!", ephemeral=True)
                return

            if self.add:
                await self.db.execute(
                    "INSERT INTO activity_points (discord_id, points) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE points = points + %s",
                    (self.target.id, amt, amt)
                )
                await interaction.response.send_message(
                    f"✅ {self.target.mention} получил {amt} очков.", ephemeral=True
                )
            else:
                await self.db.execute(
                    "UPDATE activity_points SET points = GREATEST(points - %s, 0) WHERE discord_id = %s",
                    (amt, self.target.id)
                )
                await interaction.response.send_message(
                    f"✅ У {self.target.mention} снято {amt} очков.", ephemeral=True
                )

            # ------ синхронизация с Google-таблицей ------
            sheets = self.bot.get_cog("Sheets")
            if sheets:
                await sheets.update_event_sheet()

        except Exception as e:
            logger.error(f"Points modal error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  MAIN COG  ----------
class Events(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db

    # ----- команды ивентов -----
    @app_commands.command(name="create_event", description="🎉 Создать новое событие")
    @app_commands.checks.has_any_role(*Config.ADMIN_ROLE_IDS)
    async def create_event(self, interaction: discord.Interaction):
        modal = EventCreationModal(self.db)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="complete_event", description="🏁 Завершить событие и начислить очки")
    @app_commands.describe(event_id="ID события для завершения")
    @app_commands.checks.has_any_role(*Config.ADMIN_ROLE_IDS)
    async def complete_event(self, interaction: discord.Interaction, event_id: int):
        data = await self.db.fetchone(
            "SELECT * FROM events WHERE id = %s AND status = 'active'", (event_id,)
        )
        if not data:
            await interaction.response.send_message("❌ Событие не найдено или уже завершено!", ephemeral=True)
            return
        modal = EventCompleteModal(event_id, self.db)
        await interaction.response.send_modal(modal)

    # ----- команды управления очками -----
    @app_commands.command(name="add_points", description="➕ Добавить очки пользователю (STAFF)")
    @app_commands.describe(member="Участник", amount="Кол-во очков (1-10000)")
    @app_commands.checks.has_any_role(*Config.STAFF_ROLE_IDS)
    async def add_points(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if amount < 1 or amount > 10000:
            await interaction.response.send_message("❌ 1-10000!", ephemeral=True)
            return
        modal = PointsManagementModal(member, True, self.db)
        modal.amount.default = str(amount)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="remove_points", description="➖ Снять очки у пользователя (STAFF)")
    @app_commands.describe(member="Участник", amount="Кол-во очков (1-10000)")
    @app_commands.checks.has_any_role(*Config.STAFF_ROLE_IDS)
    async def remove_points(self, interaction: discord.Interaction, member: discord.Member, amount: int):
        if amount < 1 or amount > 10000:
            await interaction.response.send_message("❌ 1-10000!", ephemeral=True)
            return
        modal = PointsManagementModal(member, False, self.db)
        modal.amount.default = str(amount)
        await interaction.response.send_modal(modal)

    # ----- публикация / обновление сообщений -----
    async def publish_event(self, interaction: discord.Interaction, event_id: int):
        data = await self.db.fetchone("SELECT * FROM events WHERE id = %s", (event_id,))
        if not data:
            return

        current = await self.db.fetchone(
            "SELECT COUNT(*) as cnt FROM event_participants WHERE event_id = %s", (event_id,)
        )
        current_cnt = current['cnt'] if current else 0

        embed = discord.Embed(
            title=f"🎉 {data['name']}",
            description=data['description'],
            color=discord.Color.blue(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="📅 Дата", value=data['event_date'], inline=True)
        embed.add_field(name="👥 Макс.", value=str(data['max_participants']), inline=True)
        embed.add_field(name="📊 Участников", value=f"{current_cnt}/{data['max_participants']}", inline=True)
        embed.set_footer(text=f"ID события: {event_id}")

        ch_id = getattr(Config, 'EVENT_CHANNEL_ID', None)
        if ch_id:
            channel = self.bot.get_channel(ch_id)
            if channel and isinstance(channel, discord.TextChannel):
                view = EventParticipateView(event_id, self.db)
                msg = await channel.send(embed=embed, view=view)
                await self.db.execute(
                    "UPDATE events SET message_id = %s, channel_id = %s WHERE id = %s",
                    (msg.id, channel.id, event_id)
                )
                return

        # fallback в текущий канал
        view = EventParticipateView(event_id, self.db)
        await interaction.followup.send(embed=embed, view=view)

    async def update_event_message(self, interaction: discord.Interaction, event_id: int):
        data = await self.db.fetchone(
            "SELECT message_id, channel_id, max_participants FROM events WHERE id = %s", (event_id,)
        )
        if not data or not data['message_id']:
            return

        channel = self.bot.get_channel(data['channel_id'])
        if not channel or not isinstance(channel, discord.TextChannel):
            return

        try:
            msg = await channel.fetch_message(data['message_id'])
            if not msg or not msg.embeds:
                return

            current = await self.db.fetchone(
                "SELECT COUNT(*) as cnt FROM event_participants WHERE event_id = %s", (event_id,)
            )
            current_cnt = current['cnt'] if current else 0

            embed = msg.embeds[0]
            for i, f in enumerate(embed.fields):
                if f.name == "📊 Участников":
                    embed.set_field_at(i, name="📊 Участников",
                                       value=f"{current_cnt}/{data['max_participants']}", inline=True)
                    break
            await msg.edit(embed=embed, view=EventParticipateView(event_id, self.db))
        except discord.NotFound:
            logger.warning(f"Event msg {data['message_id']} gone")

    async def update_event_message_completed(self, interaction: discord.Interaction, event_id: int):
        data = await self.db.fetchone(
            "SELECT message_id, channel_id FROM events WHERE id = %s", (event_id,)
        )
        if not data or not data['message_id']:
            return

        channel = self.bot.get_channel(data['channel_id'])
        if not channel or not isinstance(channel, discord.TextChannel):
            return

        try:
            msg = await channel.fetch_message(data['message_id'])
            if not msg or not msg.embeds:
                return

            embed = msg.embeds[0]
            embed.title = "✅ Событие завершено"
            embed.description = "Награды выданы участникам!"
            embed.color = discord.Color.green()
            embed.set_footer(text=f"Завершено {datetime.now(timezone.utc):%d.%m.%Y %H:%M}")
            await msg.edit(embed=embed, view=None)
        except discord.NotFound:
            logger.warning(f"Completed event msg {data['message_id']} gone")


# ----------  SETUP  ----------
async def setup(bot: commands.Bot):
    cog = Events(bot)
    await bot.add_cog(cog)
    # регистрируем view глобально, иначе после рестарта кнопки мёртвы
    bot.add_view(EventParticipateView(0, cog.db))  # 0 – заглушка, id подставится при re-attach
    logger.info("Events views registered globally")