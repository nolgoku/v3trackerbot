import asyncio
import json
import base58
import logging
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters
from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey
import os

# -------------------- CONFIG --------------------
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8220412887:AAFlduwx5d9L8VDfgWmtAEH4neKYJaoCFFw")  # Use env var for security
RPC_URL = "https://api.mainnet-beta.solana.com"
DATA_FILE = "wallets.json"
POLL_INTERVAL = 15  # seconds
MAX_SIGNATURES = 10  # Increase for better coverage
# ------------------------------------------------

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global variables
wallets_suivis = []
dernieres_tx = {}
principal_chat_id = None

# -------------------- UTILITAIRES --------------------
def load_data():
    global wallets_suivis
    try:
        with open(DATA_FILE, "r") as f:
            data = json.load(f)
            wallets_suivis = data.get("wallets", [])
            # Ensure each wallet has a 'name' field, default to address if missing
            for w in wallets_suivis:
                if "name" not in w:
                    w["name"] = w["adresse"]
    except (FileNotFoundError, json.JSONDecodeError):
        wallets_suivis = []

def save_data():
    with open(DATA_FILE, "w") as f:
        json.dump({"wallets": wallets_suivis}, f, indent=4)

def is_valid_solana_wallet(address):
    try:
        decoded = base58.b58decode(address)
        return len(decoded) == 32
    except Exception:
        return False

async def fetch_token_metadata(client, mint_address):
    """Fetch token name and symbol from Metaplex metadata (simplified)."""
    try:
        # This is a basic implementation; in production, use a proper library like metaplex-py
        # For now, return placeholders as the original code did
        return "Inconnu", "Inconnu"
    except Exception as e:
        logger.error(f"Error fetching metadata for {mint_address}: {e}")
        return "Inconnu", "Inconnu"

# -------------------- COMMANDES --------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global principal_chat_id
    principal_chat_id = update.effective_chat.id

    keyboard = [
        ["1️⃣ ➕ Ajouter un wallet à suivre"],
        ["2️⃣ 👁️ Voir les wallets suivis"],
        ["3️⃣ 🗑️ Supprimer un wallet"],
        ["4️⃣ ✏️ Renommer un wallet"],
        ["❌ Quitter"]
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    await update.message.reply_text(
        """
🤖💬 *v0TrackerBot – Surveillance Solana* 🚀

✨ **Fonctionnalités principales :**
- 🔎 Surveille les transactions on-chain d’un wallet Solana.
- 🧬 Détecte la création de nouveaux tokens SPL.
- 💸 Alerte sur les transferts de SOL natif (selon un montant minimum).
- 📊 Récupère les métadonnées principales.
- 📢 Envoie des alertes Telegram instantanées.
- ⚙️ Peut suivre plusieurs wallets simultanément.
        """,
        parse_mode="Markdown",
        reply_markup=reply_markup
    )
    context.user_data["state"] = None

# -------------------- GESTION MESSAGES --------------------
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    if text == "1️⃣ ➕ Ajouter un wallet à suivre":
        await update.message.reply_text("Entrez l'adresse Solana du wallet à suivre :")
        context.user_data["state"] = "attente_wallet"

    elif text == "2️⃣ 👁️ Voir les wallets suivis":
        if wallets_suivis:
            liste = "\n".join(
                f"• `{w['name']}` (`{w['adresse']}`) - min alerte SOL: {w.get('min_alert_sol', 0)} SOL"
                for w in wallets_suivis
            )
            await update.message.reply_text(f"👁️ *Wallets actuellement suivis :*\n{liste}", parse_mode="Markdown")
        else:
            await update.message.reply_text("Aucun wallet suivi pour le moment 👀")

    elif text == "3️⃣ 🗑️ Supprimer un wallet":
        if not wallets_suivis:
            await update.message.reply_text("Aucun wallet à supprimer.")
        else:
            liste = "\n".join(
                f"{i+1}. {w['name']} (`{w['adresse']}`)"
                for i, w in enumerate(wallets_suivis)
            )
            await update.message.reply_text(f"Sélectionnez le numéro du wallet à supprimer :\n{liste}")
            context.user_data["state"] = "attente_delete"

    elif text == "4️⃣ ✏️ Renommer un wallet":
        if not wallets_suivis:
            await update.message.reply_text("Aucun wallet à renommer.")
        else:
            liste = "\n".join(
                f"{i+1}. {w['name']} (`{w['adresse']}`)"
                for i, w in enumerate(wallets_suivis)
            )
            await update.message.reply_text(f"Sélectionnez le numéro du wallet à renommer :\n{liste}")
            context.user_data["state"] = "attente_rename_select"

    elif context.user_data.get("state") == "attente_wallet":
        wallet_address = text.strip()
        if is_valid_solana_wallet(wallet_address):
            await update.message.reply_text("Quel est le montant minimum en SOL pour recevoir une alerte sur ce wallet ?")
            context.user_data["state"] = "attente_min_alert"
            context.user_data["wallet_temp"] = wallet_address
        else:
            await update.message.reply_text("❌ Adresse Solana invalide !")
            context.user_data["state"] = None

    elif context.user_data.get("state") == "attente_min_alert":
        try:
            min_alert = float(text.strip())
            if min_alert < 0:
                raise ValueError
            await update.message.reply_text("Entrez un nom pour ce wallet (optionnel, laissez vide pour utiliser l'adresse) :")
            context.user_data["state"] = "attente_name"
            context.user_data["min_alert_temp"] = min_alert
        except ValueError:
            await update.message.reply_text("❌ Montant invalide ! Entrez un nombre positif.")
        # Note: wallet_temp is already set

    elif context.user_data.get("state") == "attente_name":
        name = text.strip() if text.strip() else context.user_data["wallet_temp"]
        wallet_entry = {
            "adresse": context.user_data["wallet_temp"],
            "min_alert_sol": context.user_data["min_alert_temp"],
            "name": name
        }
        wallets_suivis.append(wallet_entry)
        save_data()
        await update.message.reply_text(
            f"✅ Wallet ajouté : `{name}` (`{wallet_entry['adresse']}`) avec alerte SOL ≥ {wallet_entry['min_alert_sol']} SOL",
            parse_mode="Markdown"
        )
        context.user_data["state"] = None
        context.user_data.pop("wallet_temp", None)
        context.user_data.pop("min_alert_temp", None)

    elif context.user_data.get("state") == "attente_delete":
        try:
            index = int(text.strip()) - 1
            if 0 <= index < len(wallets_suivis):
                removed = wallets_suivis.pop(index)
                save_data()
                await update.message.reply_text(f"✅ Wallet supprimé : `{removed['name']}` (`{removed['adresse']}`)", parse_mode="Markdown")
            else:
                await update.message.reply_text("❌ Numéro invalide !")
        except ValueError:
            await update.message.reply_text("❌ Entrez un numéro valide.")
        context.user_data["state"] = None

    elif context.user_data.get("state") == "attente_rename_select":
        try:
            index = int(text.strip()) - 1
            if 0 <= index < len(wallets_suivis):
                context.user_data["rename_index"] = index
                await update.message.reply_text("Entrez le nouveau nom pour ce wallet :")
                context.user_data["state"] = "attente_rename_name"
            else:
                await update.message.reply_text("❌ Numéro invalide !")
                context.user_data["state"] = None
        except ValueError:
            await update.message.reply_text("❌ Entrez un numéro valide.")
            context.user_data["state"] = None

    elif context.user_data.get("state") == "attente_rename_name":
        new_name = text.strip()
        if new_name:
            index = context.user_data["rename_index"]
            wallets_suivis[index]["name"] = new_name
            save_data()
            await update.message.reply_text(f"✅ Wallet renommé : `{new_name}` (`{wallets_suivis[index]['adresse']}`)", parse_mode="Markdown")
        else:
            await update.message.reply_text("❌ Nom invalide !")
        context.user_data["state"] = None
        context.user_data.pop("rename_index", None)

    elif text == "❌ Quitter":
        await update.message.reply_text("👋 À bientôt !")
        await update.message.reply_text("Le menu est fermé. Tape /start pour recommencer.")

    else:
        await update.message.reply_text("Commande inconnue 😅. Choisis une option du menu.")

# -------------------- SURVEILLANCE --------------------
async def surveiller_wallets(bot):
    client = AsyncClient(RPC_URL)
    while True:
        try:
            for wallet_entry in wallets_suivis:
                wallet = wallet_entry["adresse"]
                min_alert = wallet_entry.get("min_alert_sol", 0)
                
                if not is_valid_solana_wallet(wallet):
                    logger.warning(f"Adresse solana invalide ignorée : {wallet}")
                    continue

                pubkey = Pubkey.from_string(wallet)
                
                
                
                
                resp = await client.get_signatures_for_address(pubkey, limit=MAX_SIGNATURES)
                txs = resp.value or []

                if wallet not in dernieres_tx:
                    dernieres_tx[wallet] = set()  # Use set for faster lookup

                new_txs = []
                for tx in reversed(txs):
                    sig = str(tx.signature)
                    if sig not in dernieres_tx[wallet]:
                        dernieres_tx[wallet].add(sig)
                        new_txs.append(sig)

                for sig in new_txs:
                    await process_transaction(client, bot, sig, wallet, min_alert)

            await asyncio.sleep(POLL_INTERVAL)
        except Exception as e:
            logger.error(f"Error in surveillance loop: {e}")
            await asyncio.sleep(POLL_INTERVAL)

async def process_transaction(client, bot, sig, wallet, min_alert):
    try:
        tx_info = await client.get_transaction(sig, encoding="jsonParsed")
        tx_result = tx_info.value
        if not tx_result:
            return

        timestamp = tx_result.block_time
        date_str = (
            datetime.utcfromtimestamp(timestamp).strftime("%d/%m/%Y - %H:%M UTC")
            if timestamp else "Inconnue"
        )

        instructions = tx_result.transaction.transaction.message.instructions

        for instr in instructions:
            parsed = getattr(instr, "parsed", None)
            if not parsed:
                continue

            instr_type = parsed.get("type")
            info = parsed.get("info", {})

            # 1. DÉTECTION D’UN NOUVEAU TOKEN SPL
            if instr.program == "spl-token" and "mint" in info:
                token_address = info.get("mint", "Inconnu")
                nom_token, symbole_token = await fetch_token_metadata(client, token_address)
                message = (
                    f"🚨 *Nouveau token détecté !*\n"
                    f"👤 Créateur : `{wallet}`\n"
                    f"🪙 Nom : {nom_token}\n"
                    f"💰 Symbole : {symbole_token}\n"
                    f"🔗 Adresse du token : `{token_address}`\n"
                    f"⏰ Date : {date_str}\n"
                    f"🔥 Statut : Token fraîchement déployé !\n"
                    f"🔗 [Voir sur Solscan](https://solscan.io/tx/{sig})"
                )
                await bot.send_message(
                    chat_id=principal_chat_id,
                    text=message,
                    parse_mode="Markdown"
                )

            # 2. DÉTECTION D’UN TRANSFERT DE SOL
            elif instr_type == "transfer" and "lamports" in info:
                montant_sol = int(info.get("lamports", 0)) / 1e9
                source = info.get("source")
                destination = info.get("destination")

                if source == wallet and montant_sol >= min_alert:
                    if is_valid_solana_wallet(destination):
                        message = (
                            f"💸 *Transfert SOL détecté !*\n"
                            f"👤 Wallet émetteur : `{wallet}`\n"
                            f"📤 Montant : {montant_sol:.4f} SOL\n"
                            f"🏦 Wallet destinataire : `{destination}`\n"
                            f"⏰ Date : {date_str}\n"
                            f"🔗 [Voir sur Solscan](https://solscan.io/tx/{sig})"
                        )
                        await bot.send_message(
                            chat_id=principal_chat_id,
                            text=message,
                            parse_mode="Markdown"
                        )
    except Exception as e:
        logger.error(f"Error processing transaction {sig}: {e}")

# -------------------- LANCEMENT --------------------
async def main():
    load_data()
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    bot = app.bot
    asyncio.create_task(surveiller_wallets(bot))

    logger.info("🤖 TrackerBot Solana en ligne...")
    await app.run_polling()

if __name__ == "__main__":
    import asyncio
    import nest_asyncio

    nest_asyncio.apply()  # Permet de réutiliser la boucle existante
    loop = asyncio.get_event_loop()
    loop.run_until_complete(main())

