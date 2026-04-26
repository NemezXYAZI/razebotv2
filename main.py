import discord
from discord.ext import commands
from config.config import Config
from database.connection import Database
from datetime import datetime
import asyncio
import os
import logging

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler('logs/bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

class ClanBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        
        super().__init__(
            command_prefix="!",  
            intents=intents,
            help_command=None
        )
        
        self.db = Database()
    
    async def setup_hook(self):
        """Initialize database and load cogs with error handling"""
        try:
            await self.db.connect()
            print("✅ Database connected successfully")
        except Exception as e:
            print(f"❌ Database connection failed: {e}")
            return
        
        # Create tables with error handling
        try:
            from database.models import CREATE_TABLES_SQL
            async with self.db.pool.acquire() as conn:
                async with conn.cursor() as cursor:
                    for statement in CREATE_TABLES_SQL.split(';'):
                        if statement.strip():
                            try:
                                await cursor.execute(statement)
                            except Exception as e:
                                if 'already exists' not in str(e).lower():
                                    logger.warning(f"Table creation warning: {e}")
            print("✅ Database tables ready")
        except Exception as e:
            print(f"❌ Database setup error: {e}")
            return
        
        # Загрузка модулей
        modules = ["cogs.tickets", "cogs.sheets", "cogs.attendance"]
        for module in modules:
            try:
                await self.load_extension(module)
                print(f"✅ Module {module} loaded")
            except Exception as e:
                print(f"⚠️ Error loading {module}: {e}")
                logger.error(f"Module loading error {module}: {e}", exc_info=True)
        
        try:
            await self.tree.sync()
            print("✅ Commands synchronized")
        except Exception as e:
            print(f"⚠️ Command sync error: {e}")
    
    async def on_ready(self):
        print(f"✅ Bot is ready! Logged in as {self.user}")
        
        tickets_cog = self.get_cog("Tickets")
        if tickets_cog:
            try:
                await tickets_cog.setup_persistent_views()
                print("✅ Persistent ticket views set up")
            except Exception as e:
                print(f"⚠️ Ticket views setup error: {e}")
        
        try:
            await self.change_presence(
                activity=discord.Activity(
                    type=discord.ActivityType.watching,
                    name="Опа, еще одна наработочка от Немца"
                )
            )
        except Exception as e:
            print(f"⚠️ Presence setup error: {e}")
    
    async def close(self):
        """Clean shutdown"""
        try:
            await self.db.close()
        except:
            pass
        await super().close()

if __name__ == "__main__":
    # Create logs directory if it doesn't exist
    os.makedirs("logs", exist_ok=True)
    
    bot = ClanBot()
    
    try:
        bot.run(Config.BOT_TOKEN)
    except Exception as e:
        print(f"❌ Bot startup failed: {e}")
        logger.critical(f"Bot startup failed: {e}", exc_info=True)