/**
 * Shared client-side utilities for LifeOS: CSRF fetch, cache-busting, toasts, escaping & calendar helpers.
 */
window.LifeOS = (() => {
    function getCookie(name) {
        const cookies = document.cookie ? document.cookie.split(';') : [];
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.startsWith(name + '=')) {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return '';
    }

    function withCacheBuster(url) {
        const sep = url.includes('?') ? '&' : '?';
        return `${url}${sep}_ts=${Date.now()}`;
    }

    async function apiFetch(url, options = {}) {
        const method = (options.method || 'GET').toUpperCase();
        const headers = Object.assign(
            { 'Accept': 'application/json' },
            options.headers || {}
        );

        let targetUrl = url;
        const fetchOptions = Object.assign({}, options, { method, headers });

        if (method === 'GET' || method === 'HEAD') {
            targetUrl = withCacheBuster(url);
            fetchOptions.cache = 'no-store';
        } else {
            headers['X-CSRFToken'] = getCookie('csrftoken');
            if (options.body && typeof options.body === 'object' && !(options.body instanceof FormData)) {
                headers['Content-Type'] = 'application/json';
                fetchOptions.body = JSON.stringify(options.body);
            }
        }

        const resp = await fetch(targetUrl, fetchOptions);
        let data = null;
        try {
            data = await resp.json();
        } catch (_) {
            data = null;
        }
        if (!resp.ok) {
            const message = (data && data.error) ? data.error : `Request failed (${resp.status})`;
            const err = new Error(message);
            err.status = resp.status;
            throw err;
        }
        return data;
    }

    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function showToast(message, variant = 'success') {
        const container = document.getElementById('lifeosToastContainer');
        if (!container) return;
        const bgClass = variant === 'danger' ? 'text-bg-danger' : (variant === 'info' ? 'text-bg-primary' : 'text-bg-dark');
        const el = document.createElement('div');
        el.className = `toast align-items-center ${bgClass} border-0 shadow`;
        el.setAttribute('role', 'alert');
        el.innerHTML = `
            <div class="d-flex">
                <div class="toast-body">${escapeHtml(message)}</div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
            </div>
        `;
        container.appendChild(el);
        const toast = new bootstrap.Toast(el, { delay: 3200 });
        toast.show();
        el.addEventListener('hidden.bs.toast', () => el.remove());
    }

    function createCalendar(element, config) {
        const calendar = new FullCalendar.Calendar(element, Object.assign({
            initialView: 'dayGridMonth',
            height: 'auto',
            headerToolbar: {
                left: 'prev,next today',
                center: 'title',
                right: 'dayGridMonth,timeGridWeek,timeGridDay'
            },
            buttonText: {
                today: 'Today',
                month: 'Month',
                week: 'Week',
                day: 'Day'
            },
            navLinks: true,
            editable: true,
            dayMaxEvents: 3,
            nowIndicator: true,
        }, config));
        calendar.render();
        return calendar;
    }

    function formatDateRangeLabel(period, startStr, endStr) {
        if (!startStr) return 'All Time';
        if (period === 'daily' || startStr === endStr) return startStr;
        return `${startStr} to ${endStr}`;
    }

    return {
        apiFetch,
        escapeHtml,
        showToast,
        createCalendar,
        formatDateRangeLabel,
    };
})();
