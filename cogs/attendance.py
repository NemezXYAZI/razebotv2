import discord
from discord.ext import commands, tasks
from discord import app_commands
from database.connection import Database
from config.config import Config
from datetime import datetime, timezone, timedelta, time
import asyncio
import logging

logger = logging.getLogger(__name__)


# ----------  MODALS  ----------
class AbsenceModal(discord.ui.Modal):
    def __init__(self, status: str, clan: str, db: Database):
        super().__init__(title="Причина отсутствия")
        self.status = status
        self.clan   = clan
        self.db     = db

    reason = discord.ui.TextInput(
        label="Почему вы не сможете быть?",
        placeholder="Укажите причину...",
        required=True,
        style=discord.TextStyle.long,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            status_map = {"not_going": "Не приду", "maybe": "Возможно приду"}

            query = """
            INSERT INTO attendance_responses (
                discord_id, discord_username, clan, cw_date, status, reason
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE status=%s, reason=%s
            """

            today  = datetime.now(timezone.utc).date()
            params = (
                interaction.user.id, str(interaction.user), self.clan, today,
                status_map[self.status], self.reason.value,
                status_map[self.status], self.reason.value
            )

            await self.db.execute(query, params)
            await self._send_reason_to_channel(interaction, status_map[self.status])
            await update_attendance_message(interaction, self.db, self.clan)

            await interaction.response.send_message("✅ Ваш ответ сохранен!", ephemeral=True)

        except Exception as e:
            logger.error(f"AbsenceModal error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)

    async def _send_reason_to_channel(self, interaction: discord.Interaction, status_text: str):
        clan_channels = {
            'RAZE':  Config.RAZE_ABSENCE_REASONS_CHANNEL_ID,
            'PM':    Config.PM_ABSENCE_REASONS_CHANNEL_ID,
            'SHIZO': Config.SHIZO_ABSENCE_REASONS_CHANNEL_ID,
            'CERB': Config.CERB_ABSENCE_REASONS_CHANNEL_ID
        }
        ch_id = clan_channels.get(self.clan)
        if not ch_id:
            return
        channel = interaction.client.get_channel(ch_id)
        if not channel or not isinstance(channel, discord.TextChannel):
            return

        today = datetime.now(timezone.utc).date()
        embed = discord.Embed(
            title=f"Причина отсутствия – {self.clan}",
            color=discord.Color.red() if self.status == "not_going" else discord.Color.yellow(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Участник", value=interaction.user.mention, inline=True)
        embed.add_field(name="Статус",   value=status_text, inline=True)
        embed.add_field(name="Дата КВ",  value=today.strftime('%d.%m.%Y'), inline=True)
        embed.add_field(name="Причина",  value=self.reason.value, inline=False)
        await channel.send(embed=embed)


# ----------  VIEW  ----------
class AttendanceView(discord.ui.View):
    def __init__(self, clan: str, db: Database):
        super().__init__(timeout=None)
        self.clan = clan
        self.db   = db

    def _check_user_clan_permission(self, interaction: discord.Interaction) -> bool:
        clan_role_map = {
            'RAZE':  Config.RAZE_ROLE_ID,
            'PM':    Config.PM_ROLE_ID,
            'SHIZO': Config.SHIZO_ROLE_ID,
            'CERB': Config.CERB_ROLE_ID
        }
        rid = clan_role_map.get(self.clan)
        return rid and any(r.id == rid for r in interaction.user.roles)

    @discord.ui.button(label="Приду", emoji="✅", style=discord.ButtonStyle.green, custom_id="attendance_will_go")
    async def will_go_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_user_clan_permission(interaction):
            await interaction.response.send_message("❌ Вы не можете голосовать в чужом клане!", ephemeral=True)
            return
        await self.handle_attendance(interaction, "Приду")

    @discord.ui.button(label="Не приду", emoji="❌", style=discord.ButtonStyle.red, custom_id="attendance_will_not_go")
    async def will_not_go_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_user_clan_permission(interaction):
            await interaction.response.send_message("❌ Вы не можете голосовать в чужом клане!", ephemeral=True)
            return
        modal = AbsenceModal("not_going", self.clan, self.db)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Возможно приду", emoji="❔", style=discord.ButtonStyle.gray, custom_id="attendance_maybe")
    async def maybe_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self._check_user_clan_permission(interaction):
            await interaction.response.send_message("❌ Вы не можете голосовать в чужом клане!", ephemeral=True)
            return
        modal = AbsenceModal("maybe", self.clan, self.db)
        await interaction.response.send_modal(modal)

    async def handle_attendance(self, interaction: discord.Interaction, status: str):
        try:
            query = """
            INSERT INTO attendance_responses (
                discord_id, discord_username, clan, cw_date, status, reason
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE status=%s, reason=%s
            """
            today  = datetime.now(timezone.utc).date()
            params = (
                interaction.user.id, str(interaction.user), self.clan, today,
                status, "", status, ""
            )
            await self.db.execute(query, params)
            await update_attendance_message(interaction, self.db, self.clan)
            await asyncio.sleep(0.5)
            await interaction.response.send_message(f"✅ Вы подтвердили участие: {status}", ephemeral=True)
        except Exception as e:
            logger.error(f"Attendance button error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  UTILS  ----------
async def update_attendance_message(interaction: discord.Interaction, db: Database, clan: str):
    try:
        message = interaction.message
        if not message or not message.embeds:
            return

        channel_map = {
            'RAZE':  Config.RAZE_ATTENDANCE_CHANNEL_ID,
            'PM':    Config.PM_ATTENDANCE_CHANNEL_ID,
            'SHIZO': Config.SHIZO_ATTENDANCE_CHANNEL_ID,
            'CERB': Config.CERB_ATTENDANCE_CHANNEL_ID
        }
        ch_id = channel_map.get(clan)
        if not ch_id:
            return
        channel = interaction.client.get_channel(ch_id)
        if not channel or not isinstance(channel, discord.TextChannel):
            return

        today = datetime.now(timezone.utc).date()
        responses = await db.fetchall(
            "SELECT discord_id, status FROM attendance_responses WHERE clan = %s AND cw_date = %s",
            (clan, today)
        )
        status_map = {r['discord_id']: r['status'] for r in responses}

        members = await db.fetchall(
            "SELECT discord_id, in_game_nickname FROM applications WHERE status = %s ORDER BY created_at ASC",
            (clan,)
        )

        roster_lines = []
        for idx, member in enumerate(members, 1):
            status = status_map.get(member['discord_id'], "⏳")
            emoji  = {"Приду": "✔️", "Не приду": "❌", "Возможно приду": "❓"}.get(status, "⏳")
            roster_lines.append(f"{idx}. {member['in_game_nickname']} - {emoji}")

        embed = message.embeds[0]
        embed.clear_fields()
        embed.add_field(
            name=f"Участники ({len(members)})",
            value="\n".join(roster_lines) or "Нет участников",
            inline=False
        )
        cw_time = getattr(Config, 'CW_TIME', '20:00 МСК')
        embed.description = f"@everyone Кто будет на КВ {today.strftime('%d.%m.%Y')} в {cw_time}, ставьте реакции"
        embed.timestamp = datetime.now(timezone.utc)

        await message.edit(embed=embed, view=AttendanceView(clan, db))
    except Exception as e:
        logger.error(f"update_attendance_message error: {e}", exc_info=True)


# ----------  COG  ----------
class AttendanceCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self.daily_post.start()
        self._reattached = False

    def cog_unload(self):
        self.daily_post.cancel()

    # ----- ре-аттач view после рестарта -----
    async def reattach_views(self):
        """Reattach views to existing attendance messages"""
        try:
            rows = await self.db.fetchall(
                "SELECT message_id, channel_id, clan FROM attendance_messages WHERE cw_date = CURDATE()"
            )
            
            for row in rows:
                try:
                    channel = self.bot.get_channel(row['channel_id'])
                    if not channel:
                        continue
                        
                    message = await channel.fetch_message(row['message_id'])
                    view = AttendanceView(self.bot, row['clan'], datetime.now().date())
                    await message.edit(view=view)
                    logger.info(f"✅ Reattached view to message {row['message_id']} in {row['clan']}")
                    
                except discord.NotFound:
                    # Message was deleted, remove from DB
                    await self.db.execute(
                        "DELETE FROM attendance_messages WHERE message_id = %s",
                        (row['message_id'],)
                    )
                except Exception as e:
                    logger.error(f"❌ Error reattaching view: {e}")
                    
        except Exception as e:
            logger.error(f"❌ Error in reattach_views: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        if self._reattached:
            return
        await asyncio.sleep(3)
        await self.reattach_views()
        self._reattached = True

    # ----- ежедневная публикация -----
    @tasks.loop(time=time(21, 0))
    async def daily_post(self):
        logger.info("🕐 daily_post started")
        await self.post_attendance_messages()

    @daily_post.before_loop
    async def before_daily_post(self):
        await self.bot.wait_until_ready()
        now = datetime.now(timezone.utc)
        target = datetime.combine(now.date(), time(21, 0), tzinfo=timezone.utc)
        if now.time() > time(21, 0):
            target += timedelta(days=1)
        wait = (target - now).total_seconds()
        logger.info(f"Waiting {wait:.0f}s until daily post")
        await asyncio.sleep(wait)

    # ----- публикация ростеров -----
    async def post_attendance_messages(self):
        channels = {
            'RAZE':  Config.RAZE_ATTENDANCE_CHANNEL_ID,
            'PM':    Config.PM_ATTENDANCE_CHANNEL_ID,
            'SHIZO': Config.SHIZO_ATTENDANCE_CHANNEL_ID,
            'CERB': Config.CERB_ATTENDANCE_CHANNEL_ID
        }
        today_str = datetime.now(timezone.utc).date().strftime('%d.%m.%Y')
        cw_time   = getattr(Config, 'CW_TIME', '20:00 МСК')

        for clan, ch_id in channels.items():
            if not ch_id:
                logger.warning(f"No channel for {clan}")
                continue
            channel = self.bot.get_channel(ch_id)
            if not channel or not isinstance(channel, discord.TextChannel):
                logger.error(f"Channel {ch_id} for {clan} invalid")
                continue

            members = await self.db.fetchall(
                "SELECT discord_id, in_game_nickname FROM applications WHERE status = %s ORDER BY created_at ASC",
                (clan,)
            )
            roster_lines = [f"{idx}. {m['in_game_nickname']} - ⏳" for idx, m in enumerate(members, 1)]
            roster_text = "\n".join(roster_lines) or "Нет участников"

            embed = discord.Embed(
                title=f"🎯 КВ состав – {clan}",
                description=f"@everyone Кто будет на КВ {today_str} в {cw_time}, ставьте реакции",
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc)
            )
            embed.add_field(name=f"Участники ({len(members)})", value=roster_text, inline=False)

            view = AttendanceView(clan, self.db)
            msg  = await channel.send(embed=embed, view=view)

            # сохраняем сообщение
            await self.db.execute(
                """INSERT INTO attendance_messages (message_id, channel_id, clan, cw_date)
                   VALUES (%s, %s, %s, CURDATE())
                   ON DUPLICATE KEY UPDATE message_id=%s, channel_id=%s""",
                (msg.id, channel.id, clan, msg.id, channel.id)
            )
            logger.info(f"Posted attendance for {clan}")
            await asyncio.sleep(2)   # анти-рейт-лимит

    # ----- ручная команда -----
    @app_commands.command(name="manual_attendance", description="📋 Отправить ростеры вручную")
    @app_commands.checks.has_any_role(*Config.ADMIN_ROLE_IDS)
    async def manual_attendance(self, interaction: discord.Interaction):
        await interaction.response.send_message("⏳ Отправляю ростеры...", ephemeral=True)
        asyncio.create_task(self.post_attendance_messages())
        try:
            await self.post_attendance_messages()
            await interaction.followup.send("✅ Ростеры отправлены!", ephemeral=True)
        except Exception as e:
            logger.error(f"Manual attendance error: {e}", exc_info=True)
            await interaction.followup.send(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  SETUP  ----------
async def setup(bot: commands.Bot):
    cog = AttendanceCog(bot)
    await bot.add_cog(cog)
    # регистрируем view глобально, иначе после рестарта кнопки мёртвы
    for clan in ('RAZE', 'PM', 'SHIZO', 'CERB'):
        bot.add_view(AttendanceView(clan, cog.db))
    logger.info("Attendance views registered globally")