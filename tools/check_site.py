#!/usr/bin/env python3
"""Проверки сайта СНТ «Ветеран»: структура, ссылки, артефакты, бюджеты, a11y.

Только стандартная библиотека Python. Запуск: python3 tools/check_site.py
Код возврата 1 — если найдены проблемы (см. список ошибок в конце).
"""
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, 'index.html')

VOID = {'meta', 'link', 'img', 'br', 'input', 'hr', 'source', 'wbr',
        'col', 'embed', 'track', 'area', 'base', 'param'}

PAGE_BUDGET_KB = 90
ASSETS_BUDGET_KB = 700

errors = []


def err(msg):
    errors.append(msg)


def ok(msg):
    print(f'  + {msg}')


class Checker(HTMLParser):
    """Собирает id, ссылки, картинки и следит за балансом тегов."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []
        self.refs = []
        self.imgs = 0
        self.imgs_no_alt = 0
        self.imgs_no_lazy_or_size = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if 'id' in d:
            self.ids.append(d['id'])
        for k in ('src', 'href'):
            v = d.get(k)
            if v:
                self.refs.append((tag, v))
        if tag == 'img':
            self.imgs += 1
            if 'alt' not in d:
                self.imgs_no_alt += 1
            if d.get('loading') != 'lazy' and 'assets/hero' not in (d.get('src') or ''):
                self.imgs_no_lazy_or_size.append(d.get('src', '?'))
            if 'width' not in d or 'height' not in d:
                self.imgs_no_lazy_or_size.append(d.get('src', '?') + ' (без width/height)')
        if tag not in VOID:
            self.stack.append((tag, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()
            return
        names = [t for t, _ in self.stack]
        if tag in names:
            while self.stack and self.stack[-1][0] != tag:
                popped = self.stack.pop()
                err(f'Тег <{popped[0]}> не закрыт перед </{tag}> (строка {self.getpos()[0]})')
            if self.stack:
                self.stack.pop()
        else:
            err(f'Блуждающий закрывающий тег </{tag}> (строка {self.getpos()[0]})')


def main():
    print('== Проверки сайта СНТ «Ветеран» ==')
    if not os.path.exists(PAGE):
        print('x index.html не найден')
        return 1
    raw = open(PAGE, encoding='utf-8').read()

    # 1. Разбор и баланс тегов
    c = Checker()
    c.feed(raw)
    c.close()
    for tag, line in c.stack:
        err(f'Тег <{tag}> не закрыт (строка {line})')
    ok(f'HTML разобран ({len(raw)} символов)')

    # 2. Уникальные id и живые якоря
    dupes = sorted(i for i, n in Counter(c.ids).items() if n > 1)
    if dupes:
        err(f'Дублирующиеся id: {dupes}')
    ids = set(c.ids)
    dead = sorted({v[1:] for _, v in c.refs if v.startswith('#') and len(v) > 1} - ids)
    if dead:
        err(f'Мёртвые якоря (нет такого id): {dead}')
    if not dupes and not dead:
        ok(f'id уникальны ({len(ids)}), якоря живые')

    # 3. Артефакты Cloudflare
    cf_patterns = [
        (r'/cdn-cgi/', 'пути /cdn-cgi/'),
        (r'__cf_email__', 'спаны __cf_email__'),
        (r'__CF\$cv\$params', 'challenge-скрипт Cloudflare'),
        (r'data-cfemail', 'атрибуты data-cfemail'),
        (r'\[email&#160;protected\]', 'заглушки [email protected]'),
    ]
    cf_found = [name for pat, name in cf_patterns if re.search(pat, raw)]
    if cf_found:
        err(f'Найдены артефакты Cloudflare: {cf_found}')
    else:
        ok('Артефактов Cloudflare нет')

    # 4. Никаких base64-картинок внутри HTML
    if re.search(r'data:image/', raw):
        err('В HTML остались base64-изображения — вынести в assets/')
    else:
        ok('Base64-изображений в HTML нет')

    # 5. Все локальные файлы существуют
    missing = set()
    for _, v in c.refs:
        if v.startswith(('http://', 'https://', 'mailto:', 'tel:', 'data:', '#', '//')) or not v:
            continue
        path = v.split('#')[0].split('?')[0]
        if path and not os.path.exists(os.path.join(ROOT, path)):
            missing.add(v)
    if missing:
        err(f'Ссылки на несуществующие файлы: {sorted(missing)}')
    else:
        ok('Все локальные ссылки ведут на существующие файлы')

    # 6. Бюджеты веса
    page_kb = len(raw.encode('utf-8')) / 1024
    if page_kb > PAGE_BUDGET_KB:
        err(f'index.html слишком тяжёлый: {page_kb:.0f} КБ > {PAGE_BUDGET_KB} КБ')
    assets_dir = os.path.join(ROOT, 'assets')
    assets_kb = 0.0
    if os.path.isdir(assets_dir):
        for f in os.listdir(assets_dir):
            assets_kb += os.path.getsize(os.path.join(assets_dir, f))
        assets_kb /= 1024
    else:
        err('Каталог assets/ не найден')
    if assets_kb > ASSETS_BUDGET_KB:
        err(f'assets/ слишком тяжёлый: {assets_kb:.0f} КБ > {ASSETS_BUDGET_KB} КБ')
    ok(f'Вес: страница {page_kb:.0f} КБ (лимит {PAGE_BUDGET_KB}), assets {assets_kb:.0f} КБ (лимит {ASSETS_BUDGET_KB})')

    # 7. Маркеры надёжности и доступности
    required = [
        ('<noscript>', 'noscript-фолбэк для .reveal'),
        ('prefers-reduced-motion', 'поддержка prefers-reduced-motion'),
        ('class="skip-link"', 'skip-link'),
        ('role="dialog"', 'семантика диалога у модального окна'),
        ('aria-modal="true"', 'aria-modal у модального окна'),
        ('aria-expanded', 'aria-expanded (бургер/FAQ)'),
        ('aria-haspopup="dialog"', 'клавиатурная доступность плиток галереи'),
        ('loading="lazy"', 'ленивая загрузка миниатюр'),
        ('name="_honey"', 'honeypot-поле формы (анти-спам)'),
        ('id="privacy"', 'секция политики конфиденциальности'),
        ('rel="icon"', 'favicon'),
    ]
    absent = [label for needle, label in required if needle not in raw]
    if absent:
        err(f'Отсутствуют маркеры: {absent}')
    else:
        ok('Маркеры надёжности/a11y на месте')

    if c.imgs_no_alt:
        err(f'{c.imgs_no_alt} тегов <img> без alt')
    if c.imgs_no_lazy_or_size:
        err(f'Изображения без width/height или lazy (кроме hero): {c.imgs_no_lazy_or_size}')
    if not c.imgs_no_alt and not c.imgs_no_lazy_or_size:
        ok(f'Изображения: {c.imgs}, alt у всех, размер/lazy проставлены')

    # 8. Сопроводительные файлы
    if not os.path.exists(os.path.join(ROOT, 'README.md')):
        err('README.md не найден')
    else:
        ok('README.md на месте')

    # Итог
    if errors:
        print()
        for e in errors:
            print(f'x {e}')
        print(f'\nПровалено проверок: {len(errors)}')
        return 1
    print('\nВсе проверки пройдены.')
    return 0


if __name__ == '__main__':
    sys.exit(main())