/* СпецТехАренда — v2 shared UI: меню, телефон, уведомления, авторизация, корзина. */
(function () {
    'use strict';

    const CART_KEY = 'sta_cart_v1';

    /* ------------------------------------------------------------------ */
    /* Toast                                                              */
    /* ------------------------------------------------------------------ */

    function showToast(message, type) {
        const container = document.getElementById('toastContainer');
        if (!container) {
            return;
        }
        const toast = document.createElement('div');
        toast.className = 'toast' + (type === 'error' ? ' is-error' : type === 'warning' ? ' is-warning' : '');
        toast.textContent = message;
        container.appendChild(toast);
        window.setTimeout(function () {
            toast.style.opacity = '0';
            window.setTimeout(function () {
                toast.remove();
            }, 200);
        }, 3600);
    }

    /* ------------------------------------------------------------------ */
    /* Auth helpers                                                       */
    /* ------------------------------------------------------------------ */

    function getAuthToken() {
        return localStorage.getItem('access_token') || '';
    }

    function getCurrentUser() {
        try {
            return JSON.parse(localStorage.getItem('user_data') || '{}');
        } catch (error) {
            return {};
        }
    }

    function apiErrorMessage(payload, fallback) {
        if (!payload) {
            return fallback;
        }
        const detail = payload.detail;
        if (typeof detail === 'string' && detail.trim()) {
            return detail;
        }
        if (detail && typeof detail === 'object') {
            const base = detail.message || payload.message || fallback;
            if (detail.conflict_order_id) {
                return base + ' (конфликтующий заказ #' + detail.conflict_order_id + ')';
            }
            return base;
        }
        return payload.message || fallback;
    }

    async function apiFetch(url, options) {
        const request = Object.assign({}, options || {});
        const headers = Object.assign({}, request.headers || {});
        const token = getAuthToken();
        if (token && !headers.Authorization) {
            headers.Authorization = 'Bearer ' + token;
        }
        request.headers = headers;
        return fetch(url, request);
    }

    async function checkAvailability(params) {
        const query = new URLSearchParams();
        Object.keys(params || {}).forEach(function (key) {
            const value = params[key];
            if (value !== undefined && value !== null && value !== '') {
                query.set(key, String(value));
            }
        });
        const response = await apiFetch('/api/v1/orders/check-availability?' + query.toString());
        if (!response.ok) {
            let body = null;
            try {
                body = await response.json();
            } catch (error) {
                /* not json */
            }
            throw new Error(apiErrorMessage(body, 'Не удалось проверить занятость техники'));
        }
        return response.json();
    }

    async function fetchAllOrders(pageSize) {
        const size = pageSize || 100;
        const items = [];
        let page = 1;
        let pages = 1;
        while (page <= pages) {
            const response = await apiFetch('/api/v1/orders?page=' + page + '&page_size=' + size);
            if (!response.ok) {
                let body = null;
                try {
                    body = await response.json();
                } catch (error) {
                    /* тело ответа не JSON */
                }
                throw new Error(apiErrorMessage(body, 'Не удалось загрузить заказы'));
            }
            const data = await response.json();
            items.push(...(data.items || []));
            pages = Number(data.pages) || 1;
            page += 1;
        }
        return items;
    }

    async function downloadFileWithAuth(url, filename) {
        const token = getAuthToken();
        if (!token) {
            showToast('Войдите в систему для скачивания документа', 'warning');
            return;
        }
        try {
            const response = await fetch(url, { headers: { Authorization: 'Bearer ' + token } });
            if (response.status === 401) {
                showToast('Сессия истекла. Войдите заново.', 'warning');
                return;
            }
            if (!response.ok) {
                let body = null;
                try {
                    body = await response.json();
                } catch (error) {
                    /* тело ответа не JSON */
                }
                showToast(apiErrorMessage(body, 'Не удалось скачать документ'), 'error');
                return;
            }
            const blob = await response.blob();
            const objectUrl = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = objectUrl;
            link.download = filename || 'document.pdf';
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.setTimeout(function () {
                URL.revokeObjectURL(objectUrl);
            }, 10000);
        } catch (error) {
            showToast('Ошибка сети при скачивании документа', 'error');
        }
    }

    async function openFileWithAuth(url) {
        const token = getAuthToken();
        if (!token) {
            showToast('Войдите в систему для просмотра документа', 'warning');
            return;
        }
        const newTab = window.open('', '_blank');
        try {
            const response = await fetch(url, { headers: { Authorization: 'Bearer ' + token } });
            if (!response.ok) {
                if (newTab) {
                    newTab.close();
                }
                let body = null;
                try {
                    body = await response.json();
                } catch (error) {
                    /* not json */
                }
                showToast(apiErrorMessage(body, 'Не удалось открыть документ'), 'error');
                return;
            }
            const blob = await response.blob();
            const objectUrl = URL.createObjectURL(blob);
            if (newTab) {
                newTab.location.href = objectUrl;
            } else {
                window.open(objectUrl, '_blank');
            }
            window.setTimeout(function () {
                URL.revokeObjectURL(objectUrl);
            }, 60000);
        } catch (error) {
            if (newTab) {
                newTab.close();
            }
            showToast('Ошибка сети при открытии документа', 'error');
        }
    }

    function updateAuthUI() {
        const user = getCurrentUser();
        const token = getAuthToken();
        const loggedIn = Boolean(token && user && user.email);
        const isStaff = loggedIn && (user.role === 'ADMIN' || user.role === 'MANAGER');
        const accountUrl = loggedIn ? (isStaff ? '/admin' : '/cabinet') : '/login';

        document.querySelectorAll('[data-account-link]').forEach(function (link) {
            link.href = accountUrl;
            link.setAttribute('aria-label', loggedIn
                ? (isStaff ? 'Панель диспетчера: ' : 'Личный кабинет: ')
                    + (user.full_name_or_company || user.email)
                : 'Войти в личный кабинет');
        });

        document.querySelectorAll('[data-account-label]').forEach(function (label) {
            label.textContent = loggedIn ? 'Личный кабинет' : 'Войти';
        });

        document.querySelectorAll('[data-auth-visible]').forEach(function (element) {
            element.classList.toggle('hidden', !loggedIn);
        });

        document.querySelectorAll('[data-guest-visible]').forEach(function (element) {
            element.classList.toggle('hidden', loggedIn);
        });
    }

    function logout() {
        const refresh = localStorage.getItem('refresh_token');
        if (refresh) {
            try {
                fetch('/api/v1/auth/logout', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ refresh_token: refresh })
                }).catch(() => {});
            } catch (e) {}
        }
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        localStorage.removeItem('user_data');
        document.cookie = 'access_token=; path=/; max-age=0';
        showToast('Сессия завершена', 'warning');
        updateAuthUI();
        window.setTimeout(function () {
            window.location.reload();
        }, 400);
    }

    function escapeHtml(str) {
        if (str === null || str === undefined) {
            return '';
        }
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function getPluralWord(count, one, few, many) {
        const abs = Math.abs(Math.floor(count));
        const mod10 = abs % 10;
        const mod100 = abs % 100;
        if (mod100 >= 11 && mod100 <= 19) {
            return many;
        }
        if (mod10 === 1) {
            return one;
        }
        if (mod10 >= 2 && mod10 <= 4) {
            return few;
        }
        return many;
    }

    function formatMoney(value) {
        const number = Number(value) || 0;
        return number.toLocaleString('ru-RU', {
            minimumFractionDigits: 0,
            maximumFractionDigits: 2
        });
    }

    /* ------------------------------------------------------------------ */
    /* Cart (localStorage)                                                */
    /* ------------------------------------------------------------------ */

    function cartRead() {
        try {
            const parsed = JSON.parse(localStorage.getItem(CART_KEY) || '[]');
            return Array.isArray(parsed) ? parsed : [];
        } catch (error) {
            return [];
        }
    }

    function cartWrite(items) {
        localStorage.setItem(CART_KEY, JSON.stringify(items));
        updateCartUI();
        window.dispatchEvent(new CustomEvent('sta:cart-change', { detail: items }));
    }

    function cartAdd(item) {
        const items = cartRead();
        const id = Number(item.id);
        const existing = items.find(function (entry) {
            return Number(entry.id) === id;
        });
        if (existing) {
            showToast('Эта машина уже добавлена в корзину', 'warning');
            return existing;
        }
        items.push(Object.assign({}, item, { id: id, added_at: Date.now() }));
        cartWrite(items);
        showToast('Добавлено в корзину');
        return item;
    }

    function cartRemove(id) {
        const items = cartRead().filter(function (entry) {
            return Number(entry.id) !== Number(id);
        });
        cartWrite(items);
    }

    function cartClear() {
        cartWrite([]);
    }

    function cartCount() {
        return cartRead().length;
    }

    function cartTotalPerShift() {
        return cartRead().reduce(function (sum, item) {
            return sum + (Number(item.price) || 0);
        }, 0);
    }

    function updateCartUI() {
        const count = cartCount();
        document.querySelectorAll('[data-cart-count]').forEach(function (element) {
            element.textContent = String(count);
            element.classList.toggle('is-visible', count > 0);
        });
        document.querySelectorAll('.cart-link').forEach(function (link) {
            link.setAttribute('aria-label', 'Корзина, ' + count + ' ' + getPluralWord(count, 'позиция', 'позиции', 'позиций'));
        });
        document.querySelectorAll('[data-cart-label]').forEach(function (element) {
            element.textContent = 'Корзина' + (count ? ' (' + count + ')' : '');
        });
        document.querySelectorAll('[data-cart-button]').forEach(function (button) {
            if (count > 0) {
                button.removeAttribute('aria-disabled');
            }
        });
    }

    function cartHas(id) {
        return cartRead().some(function (entry) {
            return Number(entry.id) === Number(id);
        });
    }

    /* ------------------------------------------------------------------ */
    /* Catalog dropdown                                                   */
    /* ------------------------------------------------------------------ */

    let closeCatalogMenu = function () {};

    function fillCatalogCounts() {
        const slots = document.querySelectorAll('[data-catalog-count]');
        if (!slots.length || !window.fetch) {
            return;
        }

        fetch('/api/v1/categories')
            .then(function (response) {
                return response.ok ? response.json() : [];
            })
            .then(function (categories) {
                const counts = {};
                categories.forEach(function (category) {
                    counts[category.slug] = Number(category.equipment_count) || 0;
                });
                slots.forEach(function (slot) {
                    const count = counts[slot.dataset.catalogCount];
                    if (typeof count !== 'number') {
                        return;
                    }
                    slot.textContent = count + ' ' + getPluralWord(count, 'модель', 'модели', 'моделей');
                });
            })
            .catch(function () {});
    }

    function initCatalogMenu() {
        const toggle = document.querySelector('[data-catalog-toggle]');
        const panel = document.getElementById('catalog-panel');
        const backdrop = document.getElementById('catalog-backdrop');
        if (!toggle || !panel) {
            return;
        }

        function setOpen(open) {
            panel.hidden = !open;
            toggle.classList.toggle('is-open', open);
            toggle.setAttribute('aria-expanded', String(open));
            if (backdrop) {
                backdrop.hidden = !open;
            }
        }

        closeCatalogMenu = function () {
            setOpen(false);
        };

        toggle.addEventListener('click', function (event) {
            event.stopPropagation();
            setOpen(panel.hidden);
        });

        panel.addEventListener('click', function (event) {
            if (event.target.closest('a')) {
                setOpen(false);
            }
        });

        if (backdrop) {
            backdrop.addEventListener('click', function () {
                setOpen(false);
            });
        }

        document.addEventListener('click', function (event) {
            if (panel.hidden) {
                return;
            }
            if (panel.contains(event.target) || toggle.contains(event.target)) {
                return;
            }
            setOpen(false);
        });

        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && !panel.hidden) {
                setOpen(false);
                toggle.focus();
            }
        });

        const desktop = window.matchMedia('(min-width: 761px)');
        const onDesktopChange = function (event) {
            if (!event.matches) {
                setOpen(false);
            }
        };
        if (desktop.addEventListener) {
            desktop.addEventListener('change', onDesktopChange);
        } else {
            desktop.addListener(onDesktopChange);
        }

        fillCatalogCounts();
    }

    /* ------------------------------------------------------------------ */
    /* Menu dialog                                                        */
    /* ------------------------------------------------------------------ */

    function initMenuDialog() {
        const dialog = document.getElementById('menu-dialog');
        const openButton = document.querySelector('[data-menu-open]');
        if (!dialog || !openButton) {
            return;
        }

        function setScrollLock(locked) {
            document.documentElement.classList.toggle('dialog-open', locked);
        }

        openButton.addEventListener('click', function () {
            if (dialog.open) {
                return;
            }
            closeCatalogMenu();
            openButton.setAttribute('aria-expanded', 'true');
            dialog.showModal();
            setScrollLock(true);
        });

        dialog.addEventListener('click', function (event) {
            if (event.target === dialog) {
                dialog.close();
            }
        });

        dialog.querySelectorAll('[data-menu-close], .menu-link, .menu-sub a, .menu-secondary a').forEach(function (link) {
            link.addEventListener('click', function () {
                dialog.close();
            });
        });

        dialog.addEventListener('close', function () {
            openButton.setAttribute('aria-expanded', 'false');
            setScrollLock(false);
            openButton.focus();
        });
    }

    /* ------------------------------------------------------------------ */
    /* Phone dialog                                                       */
    /* ------------------------------------------------------------------ */

    function initPhoneDialog() {
        const dialog = document.getElementById('phone-dialog');
        const openButton = document.querySelector('[data-phone-open]');
        if (!dialog || !openButton) {
            return;
        }

        function setScrollLock(locked) {
            document.documentElement.classList.toggle('dialog-open', locked);
        }

        openButton.addEventListener('click', function () {
            dialog.showModal();
            setScrollLock(true);
        });

        dialog.addEventListener('click', function (event) {
            if (event.target === dialog) {
                dialog.close();
            }
        });

        dialog.addEventListener('close', function () {
            setScrollLock(false);
        });
    }

    /* ------------------------------------------------------------------ */
    /* Boot                                                               */
    /* ------------------------------------------------------------------ */

    document.addEventListener('DOMContentLoaded', function () {
        initCatalogMenu();
        initMenuDialog();
        initPhoneDialog();
        updateAuthUI();
        updateCartUI();
    });

    window.STA = {
        CART_KEY: CART_KEY,
        showToast: showToast,
        getAuthToken: getAuthToken,
        getCurrentUser: getCurrentUser,
        apiFetch: apiFetch,
        fetchAllOrders: fetchAllOrders,
        apiErrorMessage: apiErrorMessage,
        downloadFileWithAuth: downloadFileWithAuth,
        openFileWithAuth: openFileWithAuth,
        updateAuthUI: updateAuthUI,
        logout: logout,
        escapeHtml: escapeHtml,
        getPluralWord: getPluralWord,
        formatMoney: formatMoney,
        cart: {
            read: cartRead,
            add: cartAdd,
            remove: cartRemove,
            clear: cartClear,
            count: cartCount,
            totalPerShift: cartTotalPerShift,
            updateUI: updateCartUI,
            has: cartHas
        },
        checkAvailability: checkAvailability
    };

    window.showToast = showToast;
    window.getAuthToken = getAuthToken;
    window.getCurrentUser = getCurrentUser;
    window.apiFetch = apiFetch;
    window.fetchAllOrders = fetchAllOrders;
    window.apiErrorMessage = apiErrorMessage;
    window.downloadFileWithAuth = downloadFileWithAuth;
    window.openFileWithAuth = openFileWithAuth;
    window.updateAuthUI = updateAuthUI;
    window.checkAvailability = checkAvailability;
    window.logout = logout;
    window.escapeHtml = escapeHtml;
    window.getPluralWord = getPluralWord;
    window.formatMoney = formatMoney;
})();
