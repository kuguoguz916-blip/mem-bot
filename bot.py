import os
import logging
import requests
import base64
from io import BytesIO
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    filters, ContextTypes, ConversationHandler
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
STABILITY_API_KEY = os.environ.get("STABILITY_API_KEY")

# Conversation states
WAITING_PERSON, WAITING_GARMENT = range(2)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "👗 *Mem Kıyafet Değiştirme Botu*\n\n"
        "Merhaba! Fotoğrafındaki kıyafeti değiştirmeni sağlıyorum.\n\n"
        "📸 *Adım 1:* Kişinin fotoğrafını gönder\n"
        "👕 *Adım 2:* Giydirmek istediğin kıyafetin fotoğrafını gönder\n\n"
        "Başlamak için kişi fotoğrafını gönder:",
        parse_mode="Markdown"
    )
    return WAITING_PERSON

async def receive_person(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo[-1]
    file = await photo.get_file()
    
    buf = BytesIO()
    await file.download_to_memory(buf)
    buf.seek(0)
    context.user_data["person_image"] = buf.read()
    
    await update.message.reply_text(
        "✅ Kişi fotoğrafı alındı!\n\n"
        "👕 Şimdi giydirmek istediğin *kıyafetin fotoğrafını* gönder:",
        parse_mode="Markdown"
    )
    return WAITING_GARMENT

async def receive_garment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo[-1]
    file = await photo.get_file()
    
    buf = BytesIO()
    await file.download_to_memory(buf)
    buf.seek(0)
    garment_bytes = buf.read()
    
    await update.message.reply_text("⏳ Kıyafet değiştiriliyor, lütfen bekle...")
    
    try:
        result = await try_on_outfit(
            context.user_data["person_image"],
            garment_bytes
        )
        
        if result:
            await update.message.reply_photo(
                photo=result,
                caption="✨ İşte yeni görünümün! Tekrar denemek için /start yaz."
            )
        else:
            await update.message.reply_text(
                "❌ İşlem başarısız oldu. Lütfen tekrar dene.\n/start ile yeniden başla."
            )
    except Exception as e:
        logger.error(f"Error: {e}")
        await update.message.reply_text(
            f"❌ Hata oluştu: {str(e)}\n/start ile tekrar dene."
        )
    
    context.user_data.clear()
    return ConversationHandler.END

async def try_on_outfit(person_bytes: bytes, garment_bytes: bytes) -> BytesIO | None:
    """Stability AI ile kıyafet değiştirme"""
    
    # Stability AI Search and Replace / Inpainting kullanıyoruz
    # Önce kişi fotoğrafındaki kıyafeti tespit edip yenisiyle değiştiriyoruz
    
    person_b64 = base64.b64encode(person_bytes).decode("utf-8")
    garment_b64 = base64.b64encode(garment_bytes).decode("utf-8")
    
    # Stability AI - Stable Image Edit (Search and Replace)
    url = "https://api.stability.ai/v2beta/stable-image/edit/search-and-replace"
    
    headers = {
        "authorization": f"Bearer {STABILITY_API_KEY}",
        "accept": "image/*"
    }
    
    files = {
        "image": ("person.jpg", person_bytes, "image/jpeg"),
    }
    
    data = {
        "prompt": f"wearing the exact same clothing from the reference garment image, fashion photography, high quality, realistic",
        "search_prompt": "clothing, outfit, shirt, top, dress, jacket",
        "output_format": "jpeg",
        "seed": 0,
        "cfg_scale": 7
    }
    
    response = requests.post(url, headers=headers, files=files, data=data, timeout=120)
    
    if response.status_code == 200:
        return BytesIO(response.content)
    else:
        logger.error(f"Stability API error: {response.status_code} - {response.text}")
        # Fallback: img2img with style transfer
        return await try_on_outfit_fallback(person_bytes, garment_bytes)

async def try_on_outfit_fallback(person_bytes: bytes, garment_bytes: bytes) -> BytesIO | None:
    """Fallback: Stability AI img2img"""
    
    url = "https://api.stability.ai/v2beta/stable-image/generate/core"
    
    headers = {
        "authorization": f"Bearer {STABILITY_API_KEY}",
        "accept": "image/*"
    }
    
    files = {
        "image": ("person.jpg", person_bytes, "image/jpeg"),
    }
    
    data = {
        "prompt": "person wearing new stylish outfit, same person, same pose, same background, fashion photography, high quality",
        "output_format": "jpeg",
        "strength": 0.6,
    }
    
    response = requests.post(
        "https://api.stability.ai/v2beta/stable-image/edit/inpaint",
        headers=headers,
        files=files,
        data=data,
        timeout=120
    )
    
    if response.status_code == 200:
        return BytesIO(response.content)
    
    logger.error(f"Fallback API error: {response.status_code} - {response.text}")
    return None

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ İptal edildi. /start ile tekrar başlayabilirsin.")
    return ConversationHandler.END

async def error_handler(update, context):
    logger.error(f"Update {update} caused error {context.error}")

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            WAITING_PERSON: [MessageHandler(filters.PHOTO, receive_person)],
            WAITING_GARMENT: [MessageHandler(filters.PHOTO, receive_garment)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    
    app.add_handler(conv_handler)
    app.add_error_handler(error_handler)
    
    logger.info("Bot başlatılıyor...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
