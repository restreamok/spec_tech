import asyncio
import logging
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.category import Category
from app.models.equipment import DeliveryType, Equipment, EquipmentStatus

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

INITIAL_CATEGORIES = [
    {
        "name": "Экскаваторы",
        "slug": "excavators",
        "description": "Гусеничные и колесные экскаваторы для котлованов, траншей, демонтажа и карьерных работ.",
        "image_url": "/static/uploads/equipment/cat_excavator.svg"
    },
    {
        "name": "Автокраны",
        "slug": "truck-cranes",
        "description": "Мобильные стреловые краны на автомобильном шасси для монтажных и погрузочно-разгрузочных работ.",
        "image_url": "/static/uploads/equipment/cat_crane.svg"
    },
    {
        "name": "Фронтальные погрузчики",
        "slug": "wheel-loaders",
        "description": "Тяжелая колесная техника для перемещения сыпучих грузов, расчистки стройплощадок и погрузки.",
        "image_url": "/static/uploads/equipment/cat_loader.svg"
    },
    {
        "name": "Автовышки",
        "slug": "aerial-platforms",
        "description": "Автогидроподъемники (коленчатые и телескопические) для высотных монтажных и фасадных работ.",
        "image_url": "/static/uploads/equipment/cat_aerial.svg"
    },
    {
        "name": "Манипуляторы",
        "slug": "manipulators",
        "description": "Грузовики с крано-манипуляторной установкой (КМУ) для совмещения транспортировки и самопогрузки.",
        "image_url": "/static/uploads/equipment/cat_manipulator.svg"
    }
]

INITIAL_EQUIPMENT = [
    # 1. Экскаваторы
    {
        "category_slug": "excavators",
        "name": "Гусеничный экскаватор Caterpillar CAT 320 GC",
        "description": "Высокопроизводительный 20-тонный экскаватор нового поколения. Оснащен мощным двигателем Cat C4.4 и ковшом увеличенной емкости для тяжелых земляных работ.",
        "price_per_shift": 750.0,
        "price_per_hour": 100.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 280.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": "Удостоверение машиниста экскаватора 6-го разряда",
        "specifications": {
            "operating_weight_kg": 20500,
            "bucket_capacity_m3": 1.0,
            "max_digging_depth_m": 6.72,
            "engine_power_kw": 107
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/cat320.jpg",
        "images": ["/static/uploads/equipment/cat320.jpg", "/static/uploads/equipment/cat320_side.jpg"]
    },
    {
        "category_slug": "excavators",
        "name": "Гусеничный экскаватор JCB JS220",
        "description": "Надежный 22-тонный экскаватор с усиленной стрелой и повышенной проходимостью для карьеров и масштабных строек.",
        "price_per_shift": 720.0,
        "price_per_hour": 95.0,
        "delivery_type": DeliveryType.LOWBOY_TRAILER,
        "delivery_price": 280.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "operating_weight_kg": 21900,
            "bucket_capacity_m3": 1.1,
            "max_digging_depth_m": 6.6,
            "engine_power_kw": 129
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/jcb_js220.jpg",
        "images": ["/static/uploads/equipment/jcb_js220.jpg"]
    },
    {
        "category_slug": "excavators",
        "name": "Колесный экскаватор Liebherr A 914 Compact",
        "description": "Компактный мобильный колесный экскаватор с малым радиусом поворота платформы. Идеален для городской застройки и коммуникационных траншей.",
        "price_per_shift": 650.0,
        "price_per_hour": 85.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 120.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": "Удостоверение тракториста-машиниста категории E",
        "specifications": {
            "operating_weight_kg": 15500,
            "bucket_capacity_m3": 0.65,
            "max_digging_depth_m": 5.4,
            "engine_power_kw": 105
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/liebherr_a914.jpg",
        "images": ["/static/uploads/equipment/liebherr_a914.jpg"]
    },

    # 2. Автокраны
    {
        "category_slug": "truck-cranes",
        "name": "Автокран Liebherr LTM 1050-3.1 (50 тонн)",
        "description": "Трехосный вседорожный мобильный кран с 38-метровой телескопической стрелой. Превосходная маневренность на сложных стройплощадках.",
        "price_per_shift": 1100.0,
        "price_per_hour": 150.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 150.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "lifting_capacity_tons": 50,
            "boom_length_m": 38,
            "max_height_m": 54,
            "axle_formula": "6x6x6"
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/liebherr_ltm1050.jpg",
        "images": ["/static/uploads/equipment/liebherr_ltm1050.jpg"]
    },
    {
        "category_slug": "truck-cranes",
        "name": "Автокран Галичанин КС-55713-1В (25 тонн, КамАЗ)",
        "description": "Популярный надежный автокран грузоподъемностью 25 тонн на вездеходном шасси КамАЗ-65115 со стрелой овалоидного профиля 28 метров.",
        "price_per_shift": 600.0,
        "price_per_hour": 80.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 90.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "lifting_capacity_tons": 25,
            "boom_length_m": 28,
            "max_height_m": 29.1,
            "chassis": "КамАЗ-65115 (6х4)"
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/galichanin_25t.jpg",
        "images": ["/static/uploads/equipment/galichanin_25t.jpg"]
    },
    {
        "category_slug": "truck-cranes",
        "name": "Автокран Ивановец КС-45717-1Р (25 тонн, Урал)",
        "description": "Вездеходный стреловой автокран с колесной формулой 6x6. Предназначен для работы в условиях бездорожья и на удаленных объектах.",
        "price_per_shift": 580.0,
        "price_per_hour": 75.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 90.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "lifting_capacity_tons": 25,
            "boom_length_m": 22,
            "chassis": "Урал-4320 (6х6)"
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/ivanovec_25t.jpg",
        "images": ["/static/uploads/equipment/ivanovec_25t.jpg"]
    },

    # 3. Фронтальные погрузчики
    {
        "category_slug": "wheel-loaders",
        "name": "Фронтальный погрузчик SDLG L956F (5 тонн)",
        "description": "Тяжелый колесный погрузчик с ковшом 3.0 м3 для карьерных и строительных перевалочных операций высокой интенсивности.",
        "price_per_shift": 520.0,
        "price_per_hour": 70.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 100.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": "Удостоверение тракториста-машиниста категории D",
        "specifications": {
            "payload_tons": 5.0,
            "bucket_capacity_m3": 3.0,
            "operating_weight_kg": 17250,
            "dump_height_m": 3.18
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/sdlg_l956f.jpg",
        "images": ["/static/uploads/equipment/sdlg_l956f.jpg"]
    },
    {
        "category_slug": "wheel-loaders",
        "name": "Фронтальный погрузчик Амкодор 332В (3.4 тонны)",
        "description": "Универсальный колесный погрузчик белорусского производства. Отличается высокой ремонтопригодностью и неприхотливостью.",
        "price_per_shift": 420.0,
        "price_per_hour": 55.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 90.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": "Удостоверение тракториста-машиниста категории D",
        "specifications": {
            "payload_tons": 3.4,
            "bucket_capacity_m3": 1.9,
            "operating_weight_kg": 10600,
            "engine_power_kw": 95
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/amkodor_332.jpg",
        "images": ["/static/uploads/equipment/amkodor_332.jpg"]
    },

    # 4. Автовышки
    {
        "category_slug": "aerial-platforms",
        "name": "Автовышка коленчатая ВС-22 (22 метра, ЗИЛ/КамАЗ)",
        "description": "Проверенный гидравлический коленчатый автоподъемник для обслуживания линий электропередач, опиловки деревьев и монтажа рекламных конструкций.",
        "price_per_shift": 480.0,
        "price_per_hour": 65.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 70.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "max_working_height_m": 22.0,
            "basket_capacity_kg": 250,
            "lateral_reach_m": 10.5
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/vs22.jpg",
        "images": ["/static/uploads/equipment/vs22.jpg"]
    },
    {
        "category_slug": "aerial-platforms",
        "name": "Автовышка телескопическая ПСС-131.18 (18 метров, ГАЗон)",
        "description": "Компактная телескопическая автовышка с поворотной люлькой и электроизоляцией до 1000В для коммунальных и фасадных задач.",
        "price_per_shift": 440.0,
        "price_per_hour": 60.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 60.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "max_working_height_m": 18.0,
            "basket_capacity_kg": 250,
            "insulation_volts": 1000
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/pss18.jpg",
        "images": ["/static/uploads/equipment/pss18.jpg"]
    },

    # 5. Манипуляторы
    {
        "category_slug": "manipulators",
        "name": "Кран-манипулятор КамАЗ-65117 с КМУ Kanglim KS1256 (7 тонн)",
        "description": "Универсальный бортовой автомобиль грузоподъемностью 12 тонн с южнокорейской КМУ (вылет стрелы 18.7 м, г/п стрелы до 7 тонн). Отличное решение «2 в 1» (доставка + монтаж).",
        "price_per_shift": 680.0,
        "price_per_hour": 90.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 80.0,
        "has_operator": True,
        "allow_without_operator": False,
        "operator_required_doc": None,
        "specifications": {
            "truck_capacity_tons": 12.0,
            "crane_capacity_tons": 7.0,
            "crane_max_reach_m": 18.7,
            "cargo_bed_length_m": 6.8
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/kamaz_kanglim.jpg",
        "images": ["/static/uploads/equipment/kamaz_kanglim.jpg"]
    },
    {
        "category_slug": "manipulators",
        "name": "Кран-манипулятор Isuzu Forward с КМУ Unic 370 (3 тонны)",
        "description": "Маневренный японский грузовик грузоподъемностью борта 5 тонн и стрелой 3 тонны для работы в стесненных городских дворах и частном секторе.",
        "price_per_shift": 490.0,
        "price_per_hour": 65.0,
        "delivery_type": DeliveryType.SELF_PROPELLED,
        "delivery_price": 70.0,
        "has_operator": True,
        "allow_without_operator": True,
        "operator_required_doc": "Водительское удостоверение категории C + допуск оператора КМУ",
        "specifications": {
            "truck_capacity_tons": 5.0,
            "crane_capacity_tons": 3.03,
            "crane_max_reach_m": 10.0,
            "cargo_bed_length_m": 5.2
        },
        "status": EquipmentStatus.AVAILABLE,
        "main_image_url": "/static/uploads/equipment/isuzu_unic.jpg",
        "images": ["/static/uploads/equipment/isuzu_unic.jpg"]
    }
]


async def seed_data():
    """Заполнение базы данных начальными категориями и позициями спецтехники."""
    logger.info("Запуск сидинга категорий и техники...")

    async with AsyncSessionLocal() as session:
        # 1. Сидинг категорий
        cat_map = {}
        for cat_data in INITIAL_CATEGORIES:
            stmt = select(Category).where(Category.slug == cat_data["slug"])
            result = await session.execute(stmt)
            category = result.scalar_one_or_none()

            if not category:
                category = Category(
                    name=cat_data["name"],
                    slug=cat_data["slug"],
                    description=cat_data["description"],
                    image_url=cat_data["image_url"]
                )
                session.add(category)
                await session.flush()
                logger.info(f"Создана категория: {category.name} (id={category.id}, slug={category.slug})")
            else:
                logger.info(f"Категория уже существует: {category.name} (id={category.id})")

            cat_map[cat_data["slug"]] = category.id

        await session.commit()

        # 2. Сидинг спецтехники
        for equip_data in INITIAL_EQUIPMENT:
            cat_slug = equip_data["category_slug"]
            cat_id = cat_map.get(cat_slug)
            if not cat_id:
                logger.warning(f"Пропуск техники {equip_data['name']}: категория {cat_slug} не найдена")
                continue

            stmt = select(Equipment).where(Equipment.name == equip_data["name"])
            result = await session.execute(stmt)
            existing = result.scalar_one_or_none()

            if not existing:
                equipment = Equipment(
                    category_id=cat_id,
                    name=equip_data["name"],
                    description=equip_data["description"],
                    price_per_shift=equip_data["price_per_shift"],
                    price_per_hour=equip_data["price_per_hour"],
                    delivery_type=equip_data["delivery_type"],
                    delivery_price=equip_data["delivery_price"],
                    has_operator=equip_data["has_operator"],
                    allow_without_operator=equip_data["allow_without_operator"],
                    operator_required_doc=equip_data["operator_required_doc"],
                    specifications=equip_data["specifications"],
                    status=equip_data["status"],
                    main_image_url=equip_data["main_image_url"],
                    images=equip_data["images"]
                )
                session.add(equipment)
                logger.info(f"Добавлена спецтехника: {equip_data['name']}")
            else:
                logger.info(f"Спецтехника уже существует: {equip_data['name']} (id={existing.id})")

        await session.commit()
        logger.info("Сидинг успешно завершен!")


if __name__ == "__main__":
    asyncio.run(seed_data())
