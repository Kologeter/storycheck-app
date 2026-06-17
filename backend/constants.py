import os


WELCOME_MESSAGES = {
    "en": [
        "👀 Welcome! Stay anonymous while viewing Instagram stories. Tap the button below and start searching",
        "🚀 Hey there! Want to browse IG stories without being noticed? You're in the right place!",
        "🔍 Enjoy private viewing of Instagram stories! Tap the button below and start searching",
        "🕵️‍♂️ Stay hidden while watching Instagram stories. Tap the button below and start searching",
        "💡 No more worries about the 'seen' status! Tap the button below and start searching"
    ],
    "ru": [
        "👀 Добро пожаловать! Сохраняйте анонимность при просмотре Instagram stories. Нажмите на кнопку ниже и выполните поиск",
        "🚀 Привет! Хотите просматривать истории в IG, оставаясь незамеченным? Вы обратились по адресу!",
        "🔍 Наслаждайтесь просмотром личных историй в Instagram! Нажмите на кнопку ниже и выполните поиск",
        "🕵️♂️ Оставайтесь скрытыми во время просмотра Instagram stories. Нажмите на кнопку ниже и выполните поиск",
        '💡 Больше не беспокойтесь о статусе "просмотрено"! Нажмите на кнопку ниже и выполните поиск'
    ],
    "es": [
        "Welcome ¡Bienvenido! Mantente en el anonimato mientras ves historias de Instagram. Toque el botón de abajo y busque",
        "Hey ¡Hola! ¿Quieres navegar por las historias de IG sin que te vean? ¡Estás en el lugar correcto!",
        "Enjoy ¡Disfruta viendo historias privadas en Instagram! Toque el botón de abajo y busque.",
        "Stay ️ Stay️ Mantente oculto mientras miras las historias de Instagram. Toque el botón de abajo y busque",
        "No ¡No más preocupaciones sobre el estado visto! Toque el botón de abajo y busque"
    ],
    "de": [
        "👀 Willkommen! Bleiben Sie anonym, während Sie Instagram-Geschichten anzeigen. Tippen Sie auf die Schaltfläche unten und suchen Sie",
        "🚀 Hallo zusammen! Möchten Sie IG-Geschichten durchsuchen, ohne gesehen zu werden? Sie sind am richtigen Ort!",
        "🔍 Genießen Sie die private Anzeige von Geschichten auf Instagram! Tippen Sie auf die Schaltfläche unten und suchen Sie.",
        "🕵️♂️ Bleib versteckt, während du Instagram-Geschichten ansiehst. Tippen Sie auf die Schaltfläche unten und suchen Sie",
        "💡 Keine Sorge mehr um den gesehenen Status! Tippen Sie auf die Schaltfläche unten und suchen Sie"
    ],
    'fr': [
        "Welcome Bienvenue! Restez anonyme lorsque vous consultez des histoires Instagram. Appuyez sur le bouton ci-dessous et recherchez",
        "Hey Hé là! Vous voulez parcourir les histoires IG sans être vu? Vous êtes au bon endroit!",
        "Enjoy Profitez d'une histoire privée sur Instagram! Appuyez sur le bouton ci-dessous et recherchez.",
        "Stay ️ Stay️ Restez caché tout en regardant des histoires Instagram. Appuyez sur le bouton ci-dessous et recherchez",
        "No Plus besoin de s'inquiéter du statut vu! Appuyez sur le bouton ci-dessous et recherchez"
    ],
    'it': [
        "Welcome Benvenuto! Rimani anonimo durante la visualizzazione di Instagram stories. Tocca il pulsante qui sotto e cerca",
        "Hey Ciao! Vuoi sfogliare le storie di IG senza essere visto? Sei nel posto giusto!",
        "Enjoy Goditi la visualizzazione di storie private su Instagram! Tocca il pulsante qui sotto e cerca.",
        "Stay ️ ️ ️ Rimani nascosto mentre guardi le storie di Instagram. Tocca il pulsante qui sotto e cerca",
        "No Non più preoccuparsi di stato visto! Tocca il pulsante qui sotto e cerca"
    ],
    'pt-br': [
        "👀 Beneath Welcome! Fique anônimo enquanto visualiza as histórias do Instagram. Toque no botão abaixo e pesquise",
        "🚀 Olá! Quer navegar pelas histórias do IG sem ser visto? Você está no lugar certo!",
        "🔍 Aproveite a visualização de histórias privadas no Instagram! Toque no botão abaixo e pesquise.",
        "🕵️‍♂️ Fique escondido enquanto assiste Stories do Instagram. Toque no botão abaixo e pesquise",
        "💡 Chega de se preocupar com o status de visto! Toque no botão abaixo e pesquise"
    ],
    'tr': [
        "👀 Hoş geldiniz! Instagram hikayelerini izlerken anonim kalın. Sadece kullanıcı adını girin!",
        "🚀 Merhaba! IG hikayelerini görünmeden mi görmek istiyorsunuz? Doğru yerdesiniz!",
        "🔍 Instagram hikayelerini özel olarak izleyin! Başlamak için bir kullanıcı adı yazın.",
        "🕵️‍♂️ Instagram hikayelerini izlerken gizli kalın. Bir kullanıcı adı girin ve gidin!",
        "💡 Artık görülen durumu hakkında endişelenmeyin! Instagram kullanıcı adınızı girin ve hikayeleri anonim olarak izleyin."
    ],
    'uz': [
        "👀 Ўзртхбга хуш келибсиз! Instagram ҳикояларини кўраётганда аноним қолинг. Қуйидаги тугмани босинг ва қидиринг",
        "🚀 У ерда салом бор! Иг ҳикояларини кўрмасдан кўриб чиқишни хоҳлайсизми? Сиз тўғри жойдасиз!",
        "🔍 Instagram-да шахсий ҳикояларни томоша қилишдан завқланинг! Қуйидаги тугмани босинг ва қидиринг.",
        "🕵️‍♂️ Instagram ҳикояларини томоша қилишда яширин қолинг. Қуйидаги тугмани босинг ва қидиринг",
        "💡 Ҳеч кўрган ҳолати ҳақида қайғурмасдан! Қуйидаги тугмани босинг ва қидиринг"
    ],
    'ar': [
        "Welcome مرحبا! البقاء مجهول أثناء عرض Instagram القصص. اضغط على الزر أدناه وابحث",
        "Hey مرحبا! تريد تصفح قصص إيغ دون أن ينظر إليها? أنت في المكان الصحيح!",
        "🔍 تتمتع الخاص قصة عرض على Instagram! اضغط على الزر أدناه وابحث.",
        "🕵كبيرة ♂ كبيرة في البقاء خفية أثناء مشاهدة Instagram القصص. اضغط على الزر أدناه وابحث",
        "No لا مزيد من القلق بشأن حالة المشاهدة! اضغط على الزر أدناه وابحث"
    ],
}

# Константы для IP-адресов
WHITE_LIST_IPS = [
    '149.154.160.0/20',
    '91.108.4.0/22'
]

WHITE_LIST_IPS_ROBOKASSA = [
    '185.59.216.65',
    '185.59.217.65'
]

# Константы для админов
admin_ids_env = os.getenv('ADMIN_IDS', '')
ADMIN_IDS = [int(id) for id in admin_ids_env.split(',') if id.strip()] if admin_ids_env else []

# Первый админ из списка ADMIN_IDS — получатель служебных уведомлений (None, если список пуст)
PRIMARY_ADMIN_ID = ADMIN_IDS[0] if ADMIN_IDS else None

SITE_URL = str(os.getenv('SITE_URL'))