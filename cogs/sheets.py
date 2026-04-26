import discord
from discord.ext import commands, tasks
from discord import app_commands
from config.sheets_client import SheetsClient
from database.connection import Database
from config.config import Config
from datetime import datetime, timezone
import asyncio
import logging

logger = logging.getLogger(__name__)

class Sheets(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self.sheets = SheetsClient()
        self.auto_update.start()
    
    def cog_unload(self):
        self.auto_update.cancel()
    
    @tasks.loop(hours=6)
    async def auto_update(self):
        """Автоматически обновляет все таблицы каждые 6 часов"""
        logger.info("🔄 Starting automatic sheets update...")
        
        try:
            for clan in ['RAZE', 'PM', 'SHIZO', 'CERB', 'Denied']:
                await self.update_clan_roster_auto(clan)
            
            await self.update_shop_sheet()
            
            logger.info("✅ Automatic sheets update completed")
            
        except Exception as e:
            logger.error(f"❌ Automatic update error: {e}", exc_info=True)
    
    @auto_update.before_loop
    async def before_auto_update(self):
        await self.bot.wait_until_ready()
    
    @app_commands.command(name="spreadsheets", description="📊 Обновить все ростеры в Google Sheets")
    async def spreadsheets(self, interaction: discord.Interaction):
        """Ручное обновление всех ростеров"""
        await interaction.response.defer(ephemeral=True)
        
        try:
            await self.update_rosters(interaction)
        except Exception as e:
            logger.error(f"Spreadsheets command error: {e}", exc_info=True)
            await interaction.followup.send(f"❌ Ошибка: {str(e)}", ephemeral=True)
    
    @app_commands.command(name="update_shop_sheet", description="🏪 Обновить таблицу магазина")
    async def update_shop_sheet_cmd(self, interaction: discord.Interaction):
        """Ручное обновление таблицы магазина"""
        await interaction.response.defer(ephemeral=True)
        
        try:
            await self.update_shop_sheet()
            await interaction.followup.send("✅ Таблица магазина обновлена!", ephemeral=True)
        except Exception as e:
            logger.error(f"Update shop sheet command error: {e}", exc_info=True)
            await interaction.followup.send(f"❌ Ошибка: {str(e)}", ephemeral=True)
    
    async def update_rosters(self, interaction: discord.Interaction):
        """Обновляет ростеры всех кланов в Google Sheets"""
        clans = ['RAZE', 'PM', 'SHIZO', 'CERB', 'Denied']
        updated = []
        errors = []
        
        for clan in clans:
            try:
                query = """
                SELECT 
                    a.id as ticket_id,
                    a.discord_id, 
                    a.discord_username, 
                    a.in_game_nickname, 
                    a.age, 
                    a.kd_ratio, 
                    a.timezone, 
                    a.activity_days, 
                    a.effective_hp_gear, 
                    a.created_at, 
                    a.denial_reason
                FROM applications a
                WHERE a.status = %s
                ORDER BY a.created_at DESC
                """
                data = await self.db.fetchall(query, (clan,))
                
                # Форматируем даты и перемещаем ticket_id в начало
                for row in data:
                    if row.get('created_at'):
                        row['created_at'] = row['created_at'].strftime('%Y-%m-%d %H:%M')
                    # Перемещаем ticket_id в начало
                    if 'ticket_id' in row:
                        ticket_id = row.pop('ticket_id')
                        new_row = {'ticket_id': ticket_id}
                        new_row.update(row)
                        row.clear()
                        row.update(new_row)
                
                success = await asyncio.to_thread(self.sheets.update_clan_roster, clan, data)
                await asyncio.sleep(1)  # Задержка чтобы не превысить лимиты Google API
                
                if success:
                    updated.append(clan)
                else:
                    errors.append(clan)
                    
            except Exception as e:
                logger.error(f"Update roster error for {clan}: {e}", exc_info=True)
                errors.append(clan)
        
        # Отправляем результаты
        if errors:
            await interaction.followup.send(
                f"✅ Обновлены: {', '.join(updated)}\n❌ Ошибки: {', '.join(errors)}", 
                ephemeral=True
            )
        else:
            await interaction.followup.send(
                f"✅ Все ростеры обновлены: {', '.join(updated)}", 
                ephemeral=True
            )
    
    async def update_clan_roster_auto(self, clan: str):
        """Автоматическое обновление ростера конкретного клана"""
        try:
            query = """
            SELECT 
                a.id as ticket_id,
                a.discord_id, 
                a.discord_username, 
                a.in_game_nickname, 
                a.age, 
                a.kd_ratio, 
                a.timezone, 
                a.activity_days, 
                a.effective_hp_gear, 
                a.created_at, 
                a.denial_reason
            FROM applications a
            WHERE a.status = %s
            ORDER BY a.created_at DESC
            """
            data = await self.db.fetchall(query, (clan,))
            
            # Форматируем данные
            for row in data:
                if row.get('created_at'):
                    row['created_at'] = row['created_at'].strftime('%Y-%m-%d %H:%M')
                if 'ticket_id' in row:
                    ticket_id = row.pop('ticket_id')
                    new_row = {'ticket_id': ticket_id}
                    new_row.update(row)
                    row.clear()
                    row.update(new_row)
            
            success = await asyncio.to_thread(self.sheets.update_clan_roster, clan, data)
            
            if success:
                logger.info(f"✅ Auto-updated {clan} roster")
                
        except Exception as e:
            logger.error(f"Auto-update roster error for {clan}: {e}", exc_info=True)

    async def update_shop_sheet(self):
        """Синхронизирует данные магазина с Google Sheets"""
        try:
            # Получаем товары магазина с статистикой
            shop_items = await self.db.fetchall("""
                SELECT 
                    si.id as ID_товара,
                    si.name as название,
                    si.description as описание,
                    si.cost as стоимость,
                    CASE 
                        WHEN si.stock = -1 THEN '∞'
                        ELSE CAST(si.stock as CHAR)
                    END as наличие,
                    COALESCE(purchases.count, 0) as куплено_раз,
                    COALESCE(SUM(ep.points_received), 0) as очков_получено
                FROM shop_items si
                LEFT JOIN (
                    SELECT item_id, COUNT(*) as count 
                    FROM purchases 
                    GROUP BY item_id
                ) purchases ON si.id = purchases.item_id
                LEFT JOIN event_participants ep ON ep.discord_id IN (
                    SELECT discord_id FROM purchases WHERE item_id = si.id
                )
                GROUP BY si.id, si.name, si.description, si.cost, si.stock, purchases.count
                ORDER BY si.cost ASC
            """)
            
            # Получаем топ пользователей по очкам
            user_stats = await self.db.fetchall("""
                SELECT 
                    aps.discord_id,
                    aps.points as текущие_очки,
                    COUNT(p.id) as покупок_сделано,
                    COALESCE(SUM(ep.points_received), 0) as очков_получено_с_событий
                FROM activity_points aps
                LEFT JOIN purchases p ON p.discord_id = aps.discord_id
                LEFT JOIN event_participants ep ON ep.discord_id = aps.discord_id AND ep.participated = TRUE
                GROUP BY aps.discord_id, aps.points
                ORDER BY aps.points DESC
                LIMIT 50
            """)
            
            # Добавляем Discord usernames
            for user in user_stats:
                member = self.bot.get_user(int(user['discord_id']))
                if member:
                    user['discord_username'] = str(member)
                else:
                    user['discord_username'] = f"ID: {user['discord_id']}"
            
            # Обновляем таблицу товаров
            if shop_items:
                shop_data = [list(shop_items[0].keys())]  # Заголовки
                for item in shop_items:
                    shop_data.append(list(item.values()))
                
                success = await asyncio.to_thread(
                    self.sheets.update_sheet_data, 
                    "Магазин", 
                    shop_data
                )
                
                if success:
                    logger.info("✅ Shop items sheet updated")
            
            # Обновляем статистику пользователей
            if user_stats:
                user_data = [list(user_stats[0].keys())]  # Заголовки
                for user in user_stats:
                    user_data.append(list(user.values()))
                
                success = await asyncio.to_thread(
                    self.sheets.update_sheet_data, 
                    "Топ_очков", 
                    user_data
                )
                
                if success:
                    logger.info("✅ User statistics sheet updated")
                    
        except Exception as e:
            logger.error(f"Shop sheet update error: {e}", exc_info=True)

async def setup(bot: commands.Bot):
    await bot.add_cog(Sheets(bot))