import os

from django.conf import settings
from django.shortcuts import render, redirect
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.http import HttpResponse, Http404
from urllib.parse import urlsplit
from .models import Lead, SiteSettings
from django.core.cache import cache
import json
import logging
import time

from .seo import REGIONS, FAQ_HOME, FAQ_PROCHISTKA, FAQ_SANTEHNIKA, FAQ_GIDRODINAMIKA, FAQ_REGIONS, REGION_SERVICE_META, TASKS
import requests

logger = logging.getLogger(__name__)

TRAVEL_POLICY = 'по Барановичам — входит в стоимость выполненных работ, при отказе оплачивается; за город — по расстоянию'


def home(request):
    return render(request, 'home.html', {'faq': FAQ_HOME, 'social_text': 'Здравствуйте! Нужен мастер', 'nav_active': 'home'})


def prochistka(request):
    crumbs = [{'url': '/prochistka-kanalizatsii/', 'name': 'Прочистка канализации в Барановичах'}]
    return render(request, 'prochistka.html', {'faq': FAQ_PROCHISTKA, 'crumbs': crumbs, 'social_text': 'Здравствуйте! Нужна прочистка канализации', 'nav_active': 'prochistka'})


def santehnika(request):
    crumbs = [{'url': '/santekhnicheskie-raboty/', 'name': 'Услуги сантехника в Барановичах'}]
    return render(request, 'santehnika.html', {'faq': FAQ_SANTEHNIKA, 'crumbs': crumbs, 'social_text': 'Здравствуйте! Нужны сантехнические работы', 'nav_active': 'santehnika'})


def about(request):
    crumbs = [{'url': '/o-nas/', 'name': 'О мастере'}]
    return render(request, 'about.html', {'crumbs': crumbs, 'social_text': 'Здравствуйте! Пишу с сайта stepanych.by, нужен мастер', 'nav_active': 'about'})


def contacts(request):
    crumbs = [{'url': '/kontakty/', 'name': 'Контакты'}]
    return render(request, 'contacts.html', {'crumbs': crumbs, 'social_text': 'Здравствуйте! У меня вопрос по услугам', 'nav_active': 'contacts'})


def privacy(request):
    crumbs = [{'url': '/politika-konfidencialnosti/', 'name': 'Политика обработки персональных данных'}]
    return render(request, 'privacy.html', {'crumbs': crumbs, 'nav_active': ''})


def error_500(request):
    return render(request, '500.html', {
        'site_phone': settings.SITE_PHONE,
        'site_phone_display': settings.SITE_PHONE_DISPLAY,
    }, status=500)


def gidrodinamika(request):
    crumbs = [{'url': '/gidrodinamicheskaya-prochistka/', 'name': 'Гидродинамическая прочистка канализации'}]
    return render(request, 'gidrodinamika.html', {'faq': FAQ_GIDRODINAMIKA, 'crumbs': crumbs, 'social_text': 'Здравствуйте! Интересует гидродинамическая прочистка канализации', 'nav_active': 'gidrodinamika'})


def regions_index(request):
    crumbs = [{'url': '/santehnik/', 'name': 'Регионы выездов'}]
    return render(request, 'regions_index.html', {'faq': FAQ_REGIONS, 'crumbs': crumbs, 'social_text': 'Здравствуйте! Нужен мастер с выездом', 'nav_active': ''})


def region(request, slug):
    item = next((r for r in REGIONS if r['slug'] == slug), None)
    if not item:
        raise Http404
    faq = [
        {'q': f"Сколько стоит выезд в {item['acc']}?", 'a': f"{item['name']} — примерно {item['km']} км от Барановичей. Выезд — по расстоянию, стоимость называю заранее, до начала работ."},
        {'q': f"Как быстро вы приезжаете в {item['acc']}?", 'a': 'По договорённости, обычно в течение одного-двух дней. Аварийные случаи — по созвону, стараюсь приехать быстрее.'},
        {'q': 'Какие работы вы выполняете на выезде?', 'a': 'Прочистка канализации и устранение засоров, а также сантехнические работы: смесители, сифоны, унитазы, подводка, стояки, отопление, водопровод.'},
    ]
    crumbs = [
        {'url': '/santehnik/', 'name': 'Регионы выездов'},
        {'url': f"/santehnik/{item['slug']}/", 'name': item['name']},
    ]
    return render(request, 'region.html', {'region': item, 'faq': faq, 'crumbs': crumbs, 'social_text': f"Здравствуйте! Нужна прочистка канализации или сантехработы в {item['name_prep']}", 'nav_active': ''})


def region_service(request, slug, service):
    item = next((r for r in REGIONS if r['slug'] == slug), None)
    meta = REGION_SERVICE_META.get(service)
    if not item or not meta:
        raise Http404
    faq = meta['region_faq'] + [
        {'q': f"Сколько стоит выезд в {item['acc']}?", 'a': f"{item['name']} — примерно {item['km']} км от Барановичей. Выезд — по расстоянию, стоимость называю заранее, до начала работ."},
        {'q': f"Как быстро вы приезжаете в {item['acc']}?", 'a': 'По договорённости, обычно в течение одного-двух дней. Аварийные случаи — по созвону, стараюсь приехать быстрее.'},
    ]
    crumbs = [
        {'url': f'/{service}/', 'name': meta['name']},
        {'url': f'/{service}/{slug}/', 'name': item['name']},
    ]
    ctx = {
        'region': item,
        'service': service,
        'meta': meta,
        'region_note': item['notes'][meta['key']],
        'faq': faq,
        'crumbs': crumbs,
        'nav_active': meta['key'],
        'social_text': meta['social'].format(prep=item['name_prep']),
    }
    return render(request, 'region_service.html', ctx)


def favicon(request):
    with open(os.path.join(settings.BASE_DIR, 'static', 'img', 'favicon.ico'), 'rb') as f:
        return HttpResponse(f.read(), content_type='image/x-icon')


def gsc_verify(request):
    return HttpResponse('google-site-verification: google836237fd6f72d14.html')


def gsc_verify_new(request):
    return HttpResponse('google-site-verification: google836237fd6f72d164.html')


def yandex_verify(request):
    html = (
        '<html>\n'
        '    <head>\n'
        '        <meta http-equiv="Content-Type" content="text/html; charset=UTF-8">\n'
        '    </head>\n'
        '    <body>Verification: 519bc6b980d12639</body>\n'
        '</html>\n'
    )
    return HttpResponse(html)


def robots(request):
    host = f'{request.scheme}://{request.get_host()}'
    txt = (
        'User-agent: *\n'
        'Allow: /\n'
        'Disallow: /admin\n'
        'Disallow: /feedback\n'
        f'Sitemap: {host}/sitemap.xml\n'
    )
    return HttpResponse(txt, content_type='text/plain; charset=utf-8')


def sitemap(request):
    host = f'{request.scheme}://{request.get_host()}'
    urls = [
        ('/', '1.0'),
        ('/prochistka-kanalizatsii/', '0.9'),
        ('/santekhnicheskie-raboty/', '0.9'),
        ('/gidrodinamicheskaya-prochistka/', '0.9'),
        ('/santehnik/', '0.8'),
        ('/o-nas/', '0.5'),
        ('/kontakty/', '0.5'),
        ('/politika-konfidencialnosti/', '0.3'),
    ]
    urls += [(f"/{t['slug']}/", '0.8') for t in TASKS]
    urls += [(f"/santehnik/{r['slug']}/", '0.7') for r in REGIONS]
    urls += [(f"/{s}/{r['slug']}/", '0.7') for r in REGIONS for s in ('prochistka-kanalizatsii', 'santekhnicheskie-raboty', 'gidrodinamicheskaya-prochistka')]
    lastmod = settings.SITEMAP_LASTMOD
    items = ''.join(
        f'<url><loc>{host}{path}</loc><lastmod>{lastmod}</lastmod><priority>{priority}</priority></url>'
        for path, priority in urls
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f'{items}</urlset>'
    )
    return HttpResponse(xml, content_type='application/xml; charset=utf-8')


PHONE_CODES_2 = ('17', '25', '29', '33', '44')
PHONE_CODES_3 = ('152', '154', '156', '159', '162', '163', '164', '165', '171', '173', '174', '176', '177', '179', '212', '213', '214', '215', '216', '222', '223', '224', '225', '226', '232', '233', '234', '235', '236')


def back_url(request):
    referer = request.META.get('HTTP_REFERER', '')
    parts = urlsplit(referer)
    if not referer or (parts.netloc and parts.netloc != request.get_host()):
        return '/#order'
    query = f'?{parts.query}' if parts.query else ''
    return f'{parts.path}{query}#order'


def normalize_phone(raw):
    digits = ''.join(ch for ch in raw if ch.isdigit())
    if digits.startswith('8375') and len(digits) == 13:
        digits = digits[1:]
    elif digits.startswith('8') and len(digits) == 11:
        digits = digits[1:]
    if digits.startswith('0') and len(digits) == 10:
        digits = '375' + digits[1:]
    if len(digits) != 12 or not digits.startswith('375'):
        return '', 'shape'
    if digits[3:5] not in PHONE_CODES_2 and digits[3:6] not in PHONE_CODES_3:
        return '', 'code'
    return '+' + digits, None


@require_POST
def feedback(request):
    settings_obj = SiteSettings.objects.first()
    if settings_obj and settings_obj.disable_leads:
        messages.error(request, 'Приём заявок временно остановлен.')
        return redirect(back_url(request))

    # Скрытое поле заполняют только боты: автозаполнение формы отключено.
    # Заявку не принимаем, но боту показываем обычный успех.
    if request.POST.get('hp_site', '').strip():
        logger.warning(
            'Honeypot triggered; lead rejected (phone=%s, description=%r)',
            request.POST.get('phone', '').strip()[:20],
            request.POST.get('description', '').strip()[:200],
        )
        messages.success(request, 'Заявка отправлена! Перезвоню в ближайшее время.')
        return redirect(back_url(request))

    # Поле заполняет JS при открытии страницы: бот шлёт форму мгновенно.
    ts_raw = request.POST.get('form_ts', '').strip()
    if ts_raw.isdigit() and 0 <= time.time() * 1000 - int(ts_raw) < 3000:
        logger.warning('Form submitted too fast; lead rejected (phone=%s)', request.POST.get('phone', '').strip()[:20])
        messages.success(request, 'Заявка отправлена! Перезвоню в ближайшее время.')
        return redirect(back_url(request))

    ip = request.META.get('REMOTE_ADDR', '')
    rl_key = f'lead_rl_{ip}'
    attempts = cache.get(rl_key, 0)
    if attempts >= 3:
        messages.error(request, 'С вашего адреса уже отправлено несколько заявок. Позвоните — так быстрее.')
        return redirect(back_url(request))

    phone_raw = request.POST.get('phone', '').strip()
    description = request.POST.get('description', '').strip()

    if not phone_raw:
        messages.error(request, 'Укажите номер телефона — перезвоню и уточню детали.')
        request.session['form_draft'] = {'phone': phone_raw, 'description': description}
        return redirect(back_url(request))

    phone, phone_error = normalize_phone(phone_raw)
    if phone_error == 'shape':
        messages.error(request, 'Проверьте номер телефона: мобильный +375 (XX) XXX-XX-XX, городской +375 (XXX) XX-XX-XX.')
        request.session['form_draft'] = {'phone': phone_raw, 'description': description}
        return redirect(back_url(request))
    if phone_error == 'code':
        messages.error(request, 'Проверьте код оператора: после +375 — 17, 25, 29, 33, 44 или трёхзначный код города.')
        request.session['form_draft'] = {'phone': phone_raw, 'description': description}
        return redirect(back_url(request))

    site_phone = settings_obj.phone if settings_obj and settings_obj.phone else settings.SITE_PHONE
    if phone == normalize_phone(site_phone)[0]:
        messages.error(request, 'Этот номер не ваш. Укажите свой номер, чтобы я мог перезвонить.')
        request.session['form_draft'] = {'phone': phone_raw, 'description': description}
        return redirect(back_url(request))

    source = (request.POST.get('page', '').strip() or request.META.get('HTTP_REFERER', ''))[:255]
    lead = Lead.objects.create(phone=phone, description=description, source=source)
    cache.set(rl_key, attempts + 1, 600)

    if settings_obj and settings_obj.bot_token:
        text = f'Новая заявка с сайта stepanych.by\n\nТелефон: {phone}\n\nОписание: {description or "Описание не указано"}\n\nСтраница: {source or "неизвестна"}'
        recipients = settings_obj.recipients_list.filter(is_active=True)
        if not recipients:
            logger.warning('Telegram recipients are not configured; lead %s saved without notification', lead.pk)
        for recipient in recipients:
            try:
                response = requests.post(
                    f'https://api.telegram.org/bot{settings_obj.bot_token}/sendMessage',
                    data={'chat_id': recipient.chat_id, 'text': text},
                    timeout=5,
                )
                response.raise_for_status()
            except Exception:
                logger.exception('Telegram notification failed for chat_id=%s, lead_id=%s', recipient.chat_id, lead.pk)
    else:
        logger.warning('Telegram bot token is not configured; lead %s saved without notification', lead.pk)

    messages.success(request, 'Заявка отправлена! Перезвоню в ближайшее время.')
    return redirect(back_url(request))


def task_page(request, slug):
    task = next((t for t in TASKS if t['slug'] == slug), None)
    if not task:
        raise Http404
    crumbs = [
        {'url': '/prochistka-kanalizatsii/', 'name': 'Прочистка канализации в Барановичах'},
        {'url': f"/{slug}/", 'name': task['crumb']},
    ]
    schemas = []
    offer_price = task.get('offer_price') or task.get('price_from')
    if task.get('service_type') and offer_price:
        offer_desc = task.get('offer_desc') or f"от {offer_price} руб, цену называю до начала работ"
        schemas.append(json.dumps({
            '@context': 'https://schema.org',
            '@type': 'Service',
            'name': task['title'],
            'serviceType': task['service_type'],
            'provider': {'@type': 'Plumber', 'name': 'Степаныч', 'telephone': settings.SITE_PHONE},
            'areaServed': {'@type': 'City', 'name': 'Барановичи'},
            'offers': {'@type': 'Offer', 'priceCurrency': 'BYN', 'price': str(offer_price), 'description': offer_desc},
        }, ensure_ascii=False))
    task_index = next(i for i, t in enumerate(TASKS) if t['slug'] == slug)
    related_tasks = [
        {'slug': TASKS[(task_index + offset) % len(TASKS)]['slug'],
         'crumb': TASKS[(task_index + offset) % len(TASKS)]['crumb']}
        for offset in (-2, -1, 1, 2, 3)
    ]
    return render(request, 'task.html', {
        'task': task,
        'crumbs': crumbs,
        'faq': task['faq'],
        'social_text': task['social_text'],
        'nav_active': 'prochistka',
        'service_schema': schemas[0] if schemas else '',
        'related_tasks': related_tasks,
    })
