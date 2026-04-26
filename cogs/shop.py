import discord
from discord.ext import commands
from discord import app_commands
from database.connection import Database
from config.config import Config
from datetime import datetime, timezone
import asyncio
import logging
from typing import List, Dict, Any   # ← добавили импорты

logger = logging.getLogger(__name__)


# ----------  MODALS  ----------
class ShopPurchaseModal(discord.ui.Modal, title="Покупка товара"):
    def __init__(self, item_id: int, item_name: str, cost: int, stock: int, db: Database):
        super().__init__()
        self.item_id   = item_id
        self.item_name = item_name
        self.cost      = cost
        self.stock     = stock
        self.db        = db

    quantity = discord.ui.TextInput(
        label="Количество",
        placeholder="1",
        required=True,
        max_length=3
    )
    game_nickname = discord.ui.TextInput(
        label="Ваш игровой никнейм",
        placeholder="Укажите никнейм для выдачи товара",
        required=True,
        max_length=100
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            # 1. валидируем кол-во
            if not self.quantity.value.isdigit():
                await interaction.response.send_message("❌ Количество – число от 1 до 999!", ephemeral=True)
                return
            qty = int(self.quantity.value)
            if qty < 1 or qty > 999:
                await interaction.response.send_message("❌ От 1 до 999 штук!", ephemeral=True)
                return

            total_cost = self.cost * qty

            # 2. проверяем баланс
            bal = await self.db.fetchone(
                "SELECT points FROM activity_points WHERE discord_id = %s", (interaction.user.id,)
            )
            current = bal['points'] if bal else 0
            if current < total_cost:
                await interaction.response.send_message(
                    f"❌ Недостаточно очков! Нужно: {total_cost}, у вас: {current}", ephemeral=True
                )
                return

            # 3. проверяем stock
            if self.stock != -1 and self.stock < qty:
                await interaction.response.send_message(f"❌ В наличии только {self.stock} шт.!", ephemeral=True)
                return

            # 4. списываем очки
            await self.db.execute(
                "UPDATE activity_points SET points = points - %s WHERE discord_id = %s",
                (total_cost, interaction.user.id)
            )

            # 5. уменьшаем stock
            if self.stock != -1:
                await self.db.execute(
                    "UPDATE shop_items SET stock = stock - %s WHERE id = %s", (qty, self.item_id)
                )

            # 6. создаём покупку
            purchase_id = await self.db.execute(
                "INSERT INTO purchases (discord_id, item_id, quantity, game_nickname) VALUES (%s, %s, %s, %s)",
                (interaction.user.id, self.item_id, qty, self.game_nickname.value)
            )

            await interaction.response.send_message(
                f"✅ Покупка успешна! ID: {purchase_id}\nКол-во: {qty}, списано: {total_cost} очков.",
                ephemeral=True
            )

            # 7. обновляем сообщение магазина + Google-таблица
            shop_cog = interaction.client.get_cog("Shop")
            if shop_cog:
                asyncio.create_task(shop_cog.publish_shop_message())
                asyncio.create_task(shop_cog.send_purchase_notification(interaction, purchase_id, self.item_name,
                                                                        self.game_nickname.value, qty))

        except Exception as e:
            logger.error(f"Shop purchase error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


class ShopManagementModal(discord.ui.Modal, title="Добавить товар"):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db

    name = discord.ui.TextInput(
        label="Название товара",
        placeholder="Пример: Морфин'",
        required=True,
        max_length=100
    )

    description = discord.ui.TextInput(
        label="Описание товара",
        placeholder="Опишите что дает этот товар...",
        required=True,
        style=discord.TextStyle.long,
        max_length=500
    )

    cost = discord.ui.TextInput(
        label="Стоимость в очках",
        placeholder="Пример: 500",
        required=True,
        max_length=10
    )

    stock = discord.ui.TextInput(
        label="Количество (-1 для бесконечного)",
        placeholder="Пример: 10 или -1",
        required=True,
        max_length=10
    )

    role_reward = discord.ui.TextInput(
        label="ID роли награды (необязательно)",
        placeholder="Оставьте пустым если без роли",
        required=False,
        max_length=20
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            if not self.cost.value.isdigit():
                await interaction.response.send_message("❌ Стоимость должна быть числом!", ephemeral=True)
                return
            if not self.stock.value.lstrip('-').isdigit():
                await interaction.response.send_message("❌ Количество должно быть числом!", ephemeral=True)
                return

            cost = int(self.cost.value)
            stock = int(self.stock.value)
            role_id = int(self.role_reward.value) if self.role_reward.value else None

            if cost < 1:
                await interaction.response.send_message("❌ Стоимость должна быть больше 0!", ephemeral=True)
                return

            query = """
            INSERT INTO shop_items (name, description, cost, stock, role_reward_id)
            VALUES (%s, %s, %s, %s, %s)
            """
            params = (self.name.value, self.description.value, cost, stock, role_id)
            item_id = await self.db.execute(query, params)

            await interaction.response.send_message(
                f"✅ Товар добавлен! ID: {item_id}\nНазвание: {self.name.value}\nСтоимость: {cost} очков.",
                ephemeral=True
            )

            # ------ Google-таблица ------
            sheets = self.bot.get_cog("Sheets")
            if sheets:
                asyncio.create_task(sheets.update_shop_sheet([]))   # пустой список = просто обновим заголовки

        except Exception as e:
            logger.error(f"Shop management error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)


# ----------  PERSISTENT VIEW  ----------
class ShopView(discord.ui.View):
    def __init__(self, items: list, db: Database):
        super().__init__(timeout=None)   # бесконечный таймаут
        self.items = items
        self.db   = db
        self.current_page = 0
        self.message = None

    async def update_message(self):
        if not self.items:
            embed = discord.Embed(title="🏪 Магазин событий", description="Магазин пуст!", color=discord.Color.red())
            await self.message.edit(embed=embed, view=None)
            return

        item = self.items[self.current_page]

        embed = discord.Embed(title=f"🏪 {item['name']}", description=item['description'], color=discord.Color.gold())
        embed.add_field(name="💰 Стоимость", value=f"{item['cost']} очков", inline=True)
        stock_text = "∞" if item['stock'] == -1 else f"{item['stock']} шт."
        embed.add_field(name="📦 В наличии", value=stock_text, inline=True)
        if item['role_reward_id']:
            role = self.message.guild.get_role(item['role_reward_id'])
            if role:
                embed.add_field(name="🏆 Награда", value=f"Роль {role.mention}", inline=True)
        embed.set_footer(text=f"Товар {self.current_page + 1} из {len(self.items)}")

        self.prev_button.disabled = self.current_page == 0
        self.next_button.disabled = self.current_page == len(self.items) - 1
        self.buy_button.disabled  = item['stock'] == 0

        await self.message.edit(embed=embed, view=self)

    @discord.ui.button(label="◀️", style=discord.ButtonStyle.gray, custom_id="shop_prev")
    async def prev_button(self, interaction: discord.Interaction, _):
        if self.current_page > 0:
            self.current_page -= 1
            await self.update_message()
        await interaction.response.defer()

    @discord.ui.button(label="Купить", style=discord.ButtonStyle.green, custom_id="shop_buy")
    async def buy_button(self, interaction: discord.Interaction, _):
        item = self.items[self.current_page]
        modal = ShopPurchaseModal(item['id'], item['name'], item['cost'], item['stock'], self.db)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.gray, custom_id="shop_next")
    async def next_button(self, interaction: discord.Interaction, _):
        if self.current_page < len(self.items) - 1:
            self.current_page += 1
            await self.update_message()
        await interaction.response.defer()


# ----------  MAIN COG  ----------
class Shop(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self._reattached = False

    # ----- re-attach после рестарта -----
    async def reattach_shop_view(self):
        row = await self.db.fetchone(
            "SELECT message_id, channel_id FROM shop_messages WHERE created_at = CURDATE() LIMIT 1"
        )
        if not row:
            return
        channel = self.bot.get_channel(row['channel_id'])
        if not channel:
            return
        try:
            msg = await channel.fetch_message(row['message_id'])
            items = await self.db.fetchall(
                "SELECT * FROM shop_items WHERE stock != 0 ORDER BY cost ASC"
            )
            view = ShopView(items, self.db)
            self.bot.add_view(view, message_id=msg.id)
            logger.info(f"Re-attached shop view msg {msg.id}")
        except discord.NotFound:
            logger.warning("Shop message gone, skip re-attach")
        except Exception as e:
            logger.error(f"Re-attach shop: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        if self._reattached:
            return
        await asyncio.sleep(3)
        await self.reattach_shop_view()
        self._reattached = True

    # ----- публикация / обновление сообщения -----
    async def publish_shop_message(self):
        """Публикует/обновляет сообщение магазина за сегодня."""
        row = await self.db.fetchone(
            "SELECT message_id, channel_id FROM shop_messages WHERE created_at = CURDATE() LIMIT 1"
        )
        channel = None
        if row:
            channel = self.bot.get_channel(row['channel_id'])
        if not channel or not isinstance(channel, discord.TextChannel):
            ch_id = getattr(Config, 'SHOP_CHANNEL_ID', None)
            if not ch_id:
                logger.warning("SHOP_CHANNEL_ID not set")
                return
            channel = self.bot.get_channel(ch_id)
            if not channel or not isinstance(channel, discord.TextChannel):
                logger.error("Shop channel invalid")
                return

        items = await self.db.fetchall(
            "SELECT * FROM shop_items WHERE stock != 0 ORDER BY cost ASC"
        )
        balance_result = await self.db.fetchone(
            "SELECT points FROM activity_points WHERE discord_id = %s", (channel.guild.me.id,)
        )
        current_balance = balance_result['points'] if balance_result else 0

        embed = discord.Embed(
            title="🏪 Магазин событий",
            description=f"Баланс бота: **{current_balance}** очков",
            color=discord.Color.gold()
        )
        if not items:
            embed.description = "На данный момент товаров нет."
        else:
            for it in items:
                stock = "∞" if it['stock'] == -1 else f"{it['stock']} шт."
                embed.add_field(
                    name=it['name'],
                    value=f"{it['cost']} очков | {stock}",
                    inline=True
                )

        view = ShopView(items, self.db)
        if row:   # редактируем существующее
            try:
                msg = await channel.fetch_message(row['message_id'])
                await msg.edit(embed=embed, view=view)
                view.message = msg
            except discord.NotFound:
                row = None   # fall-through к новому сообщению

        if not row:  # создаём новое
            msg = await channel.send(embed=embed, view=view)
            view.message = msg
            await self.db.execute(
                """INSERT INTO shop_messages (message_id, channel_id, created_at)
                   VALUES (%s, %s, CURDATE())
                   ON DUPLICATE KEY UPDATE message_id=%s, channel_id=%s""",
                (msg.id, channel.id, msg.id, channel.id)
            )
            logger.info(f"Posted shop message {msg.id}")

    # ----- слэш-команды -----
    @app_commands.command(name="shop", description="🏪 Открыть магазин событий")
    async def shop(self, interaction: discord.Interaction):
        await interaction.response.send_message("⏳ Обновляю магазин...", ephemeral=True)
        # весь тяжёлый код – в фон, чтобы не блокировать gateway
        asyncio.create_task(self.publish_shop_message())

    @app_commands.command(name="add_shop_item", description="➕ Добавить товар в магазин")
    @app_commands.checks.has_any_role(*Config.ADMIN_ROLE_IDS)
    async def add_shop_item(self, interaction: discord.Interaction):
        modal = ShopManagementModal(self.db)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="shop_remove", description="🗑 Удалить товар из магазина (STAFF)")
    @app_commands.describe(item_name="Название предмета (точно как в таблице)")
    @app_commands.checks.has_any_role(*Config.STAFF_ROLE_IDS)
    async def shop_remove(self, interaction: discord.Interaction, item_name: str):
        await interaction.response.defer(ephemeral=True)
        row = await self.db.fetchone("SELECT id FROM shop_items WHERE item_name = %s", (item_name,))
        if not row:
            await interaction.followup.send("❌ Предмет не найден.", ephemeral=True)
            return
        await self.db.execute("DELETE FROM shop_items WHERE item_name = %s", (item_name,))
        await interaction.followup.send(f"✅ Предмет **{item_name}** удалён.", ephemeral=True)
        asyncio.create_task(self.publish_shop_message())   # обновляем сообщение
        # ------ Google-таблица ------
        sheets = self.bot.get_cog("Sheets")
        if sheets:
            shop_data = [[it['name'], it['cost'], it['stock']] for it in
                         await self.db.fetchall("SELECT name, cost, stock FROM shop_items WHERE stock != 0 ORDER BY cost ASC")]
            asyncio.create_task(sheets.update_shop_sheet(shop_data))

    @app_commands.command(name="my_points", description="💰 Проверить свой баланс очков")
    async def my_points(self, interaction: discord.Interaction):
        try:
            res = await self.db.fetchone("SELECT points FROM activity_points WHERE discord_id = %s",
                                         (interaction.user.id,))
            points = res['points'] if res else 0
            embed = discord.Embed(title="💰 Ваш баланс", description=f"У вас **{points}** очков активности",
                                  color=discord.Color.green())
            await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception as e:
            logger.error(f"My points error: {e}", exc_info=True)
            await interaction.response.send_message(f"❌ Ошибка: {str(e)}", ephemeral=True)

    # ----- уведомление стаффа + Google-таблица -----
    async def send_purchase_notification(self, interaction: discord.Interaction, purchase_id: int,
                                         item_name: str, game_nickname: str, qty: int = 1):
        try:
            ch_id = getattr(Config, 'SHOP_NOTIFICATIONS_CHANNEL_ID', None)
            if not ch_id:
                return
            channel = self.bot.get_channel(ch_id)
            if not channel or not isinstance(channel, discord.TextChannel):
                return

            embed = discord.Embed(
                title="🛒 Новая покупка",
                description=f"**Товар:** {item_name} ×{qty}\n"
                            f"**Покупатель:** {interaction.user.mention}\n"
                            f"**Игровой ник:** {game_nickname}",
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc)
            )

            async def confirm_delivery(btn_interaction: discord.Interaction):
                await self.db.execute("UPDATE purchases SET delivered = TRUE, delivered_at = NOW() WHERE id = %s",
                                      (purchase_id,))
                await btn_interaction.response.send_message("✅ Товар отмечен как выдан!", ephemeral=True)

            confirm_btn = discord.ui.Button(label="Отметить выданным", style=discord.ButtonStyle.green,
                                            custom_id=f"confirm_{purchase_id}")
            confirm_btn.callback = confirm_delivery
            view = discord.ui.View().add_item(confirm_btn)

            await channel.send(embed=embed, view=view)

            # ------ Google-таблица ------
            sheets = self.bot.get_cog("Sheets")
            if sheets:
                shop_data = [[it['name'], it['cost'], it['stock']] for it in
                             await self.db.fetchall("SELECT name, cost, stock FROM shop_items WHERE stock != 0 ORDER BY cost ASC")]
                asyncio.create_task(sheets.update_shop_sheet(shop_data))

        except Exception as e:
            logger.error(f"Purchase notification error: {e}", exc_info=True)


# ----------  SETUP  ----------
async def setup(bot: commands.Bot):
    cog = Shop(bot)
    await bot.add_cog(cog)
    bot.add_view(ShopView([], cog.db))  # регистрируем persistent view
    logger.info("Shop views registered globally")