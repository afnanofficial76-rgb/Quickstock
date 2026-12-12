/**
 * StockSenseAI — Intelligent Inventory Management & Demand Forecasting
 * Minimal, aesthetic, production-ready dashboard.
 * Supports:
 * - Authentication: Sign In, Sign Up (Create Account), Forgot Password (Reset)
 * - Suppliers Management: Add new suppliers, edit existing suppliers, lead times, delete
 * - Full Point-of-Sale (POS) with Indian Rupees (₹)
 * - 30-Day simplified time horizon & 10 daily kirana products
 * - Machine Learning demand forecasting (Ridge Regression) & automated purchase recommendations
 */

// ==========================================
// Application State & Storage
// ==========================================

function isStaffAuthenticated(user = state.user, token = state.token) {
  return Boolean(token && user && (user.role === 'admin' || user.role === 'staff'));
}

function resolveRouteViewMode() {
  const path = window.location.pathname;
  const hash = window.location.hash;
  const params = new URLSearchParams(window.location.search);
  if (path === '/store' || hash === '#store' || params.get('store') === '1') {
    return 'store';
  }
  if (path === '/staff' || path === '/login' || hash === '#staff') {
    return isStaffAuthenticated() ? 'app' : 'staff_auth';
  }
  return isStaffAuthenticated() ? 'app' : 'landing';
}

const initialToken = localStorage.getItem('stocksense_token') || null;
const initialUser = JSON.parse(localStorage.getItem('stocksense_user') || 'null');

const state = {
  token: initialToken,
  user: initialUser,
  viewMode: (() => {
    const path = window.location.pathname;
    const hash = window.location.hash;
    const params = new URLSearchParams(window.location.search);
    if (path === '/store' || hash === '#store' || params.get('store') === '1') return 'store';
    const hasStaff = Boolean(initialToken && initialUser && (initialUser.role === 'admin' || initialUser.role === 'staff'));
    if (path === '/staff' || path === '/login' || hash === '#staff') return hasStaff ? 'app' : 'staff_auth';
    return hasStaff ? 'app' : 'landing';
  })(),
  authMode: 'login', // 'login' | 'signup' | 'forgot'
  authError: null,
  authSubmitting: false,
  staffLoginViaOtp: false,
  staffOtpChallenge: null,
  otpConfig: { loaded: false, otp_configured: false, channels: { email: false, sms: false }, supported_channels: [], expiry_seconds: 300, resend_cooldown_seconds: 30, message: '' },
  activeTab: 'dashboard',
  unreadAlertsCount: 0,
  pendingOrdersCount: 0,
  notifications: [],
  kpis: null,
  categories: [],
  suppliers: [],
  products: [],
  toast: null,
  toastTimeout: null,
  modal: null,
  chartInstances: {},
  // Customer online storefront state
  customerToken: localStorage.getItem('stockroom_customer_token') || null,
  customerUser: JSON.parse(localStorage.getItem('stockroom_customer_user') || 'null'),
  customerAuthMode: 'login', // 'login' | 'signup' | 'forgot'
  customerAuthSubmitting: false,
  customerAuthError: null,
  customerLoginViaOtp: false,
  customerOtpChallenge: null,
  customerProfileSaving: false,
  customerProfileError: null,
  customerProfileSuccess: null,
  storeTab: 'catalog', // 'catalog' | 'orders' | 'account' | 'profile'
  storeProducts: [],
  storeCategories: [],
  storeSearch: '',
  storeCategory: '',
  storeLoading: false,
  storeError: null,
  storePaymentConfig: { gateway: 'razorpay', upi_configured: false, webhook_configured: false, mode: 'unconfigured', key_id: '', supported_upi_flows: ['intent', 'qr'] },
  cart: JSON.parse(localStorage.getItem('stockroom_cart') || '[]'),
  submittingOrder: false,
  upiPaymentProcessing: null, // order_number while verifying or opening gateway
  upiPaymentBanner: null, // { order_number, type: 'processing'|'success'|'error'|'info', message }
  checkoutIdempotencyKey: null,
  checkoutError: null,
  checkoutFieldErrors: {},
  checkoutForm: {
    customer_name: '',
    customer_phone: '',
    delivery_street: '',
    delivery_city: '',
    delivery_state: '',
    delivery_pin_code: '',
    payment_method: '',
    notes: '',
    save_to_profile: true
  },
  lastOrderConfirmation: null,
  lastOrderPaymentInfo: null,
  customerOrders: JSON.parse(localStorage.getItem('stockroom_customer_orders') || '[]'),
  customerAccountOrderNumbers: [],
  customerOrdersDetails: [],
  customerOrdersLoading: false,
  // Staff order management state
  staffOrders: [],
  staffOrderCounts: {},
  staffOrdersFilter: '',
  staffOrdersSearch: ''
};

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function saveCart() {
  localStorage.setItem('stockroom_cart', JSON.stringify(state.cart));
  state.checkoutIdempotencyKey = null;
}

function saveCustomerOrders() {
  localStorage.setItem('stockroom_customer_orders', JSON.stringify(state.customerOrders));
}

function isCustomerAuthenticated() {
  return Boolean(state.customerToken && state.customerUser && state.customerUser.role === 'customer');
}

function prefillCheckoutFromCustomerProfile(force = false) {
  if (!isCustomerAuthenticated()) return;
  const u = state.customerUser;
  const map = {
    customer_name: u.full_name || '',
    customer_phone: u.phone || '',
    delivery_street: u.delivery_street || '',
    delivery_city: u.delivery_city || '',
    delivery_state: u.delivery_state || '',
    delivery_pin_code: u.delivery_pin_code || ''
  };
  for (const [k, v] of Object.entries(map)) {
    if (force || !(state.checkoutForm[k] || '').trim()) {
      state.checkoutForm[k] = v;
    }
  }
}

function saveCustomerSession(token, customer) {
  state.customerToken = token;
  state.customerUser = customer;
  localStorage.setItem('stockroom_customer_token', token);
  localStorage.setItem('stockroom_customer_user', JSON.stringify(customer));
  prefillCheckoutFromCustomerProfile(false);
}

function clearCustomerSession(notify = true) {
  if (state.customerToken) {
    fetch('/api/store/auth/logout', {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${state.customerToken}` }
    }).catch(() => {});
  }
  state.customerToken = null;
  state.customerUser = null;
  state.customerAccountOrderNumbers = [];
  state.customerOrdersDetails = [];
  state.lastOrderConfirmation = null;
  state.checkoutError = null;
  state.checkoutFieldErrors = {};
  state.checkoutForm = {
    customer_name: '',
    customer_phone: '',
    delivery_street: '',
    delivery_city: '',
    delivery_state: '',
    delivery_pin_code: '',
    payment_method: '',
    notes: '',
    save_to_profile: true
  };
  localStorage.removeItem('stockroom_customer_token');
  localStorage.removeItem('stockroom_customer_user');
  if (state.storeTab === 'profile') {
    state.storeTab = 'catalog';
  }
  if (notify) showToast('info', 'Signed out of your customer account.');
}

function getCombinedCustomerOrdersBadgeCount() {
  if (!isCustomerAuthenticated()) {
    return state.customerOrders.length;
  }
  const acctSet = new Set(state.customerAccountOrderNumbers || []);
  let guestExtra = 0;
  for (const ref of state.customerOrders) {
    if (!acctSet.has(ref.order_number)) guestExtra += 1;
  }
  return acctSet.size + guestExtra;
}

async function apiStore(endpoint, method = 'GET', data = null, headers = {}) {
  const defaultHeaders = {
    'Content-Type': 'application/json',
    ...(state.customerToken ? { 'Authorization': `Bearer ${state.customerToken}` } : {})
  };
  const config = {
    method,
    headers: { ...defaultHeaders, ...headers }
  };
  if (data) {
    config.body = typeof data === 'string' ? data : JSON.stringify(data);
  }
  const res = await fetch(`/api${endpoint}`, config);
  if (res.status === 401 && state.customerToken) {
    clearCustomerSession(false);
    showToast('error', 'Your customer session expired. Please sign in again.');
  }
  const json = await res.json();
  if (!res.ok || json.success === false) {
    throw new Error(json.error || `Request failed with status ${res.status}`);
  }
  return json;
}

function generateIdempotencyKey() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return 'ord-' + window.crypto.randomUUID();
  }
  return 'ord-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10);
}

// ==========================================
// API Client
// ==========================================

async function api(endpoint, method = 'GET', data = null, headers = {}) {
  const defaultHeaders = {
    'Content-Type': 'application/json',
    ...(state.token ? { 'Authorization': `Bearer ${state.token}` } : {})
  };

  const config = {
    method,
    headers: { ...defaultHeaders, ...headers }
  };

  if (data) {
    if (typeof data === 'string') {
      config.body = data;
    } else {
      config.body = JSON.stringify(data);
    }
  }

  try {
    const res = await fetch(`/api${endpoint}`, config);
    if (res.status === 401) {
      if (state.token) {
        logout(false);
        showToast('error', 'Session expired. Please sign in again.');
      }
      throw new Error('Authentication required');
    }

    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('text/csv')) {
      return await res.text();
    }

    const json = await res.json();
    if (!res.ok || json.success === false) {
      throw new Error(json.error || `Request failed with status ${res.status}`);
    }
    return json;
  } catch (err) {
    console.error(`API Error on ${method} ${endpoint}:`, err);
    throw err;
  }
}

// ==========================================
// Minimal Aesthetic Toast & Modal Helpers
// ==========================================

function showToast(type, message, title = '') {
  if (state.toastTimeout) clearTimeout(state.toastTimeout);
  state.toast = { type, message, title };
  renderToast();
  state.toastTimeout = setTimeout(() => {
    state.toast = null;
    renderToast();
  }, 4000);
}

function renderToast() {
  const container = document.getElementById('toast-container');
  if (!container) return;
  if (!state.toast) {
    container.innerHTML = '';
    return;
  }

  const { type, message, title } = state.toast;
  const colors = {
    success: 'bg-emerald-50/90 border-emerald-200 text-emerald-900',
    error: 'bg-rose-50/90 border-rose-200 text-rose-900',
    warning: 'bg-amber-50/90 border-amber-200 text-amber-900',
    info: 'bg-zinc-900 text-white border-zinc-200'
  };

  const icons = {
    success: `<svg class="w-4 h-4 text-emerald-600" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>`,
    error: `<svg class="w-4 h-4 text-rose-600" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg>`,
    warning: `<svg class="w-4 h-4 text-amber-600" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"/></svg>`,
    info: `<svg class="w-4 h-4 text-zinc-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>`
  };

  container.innerHTML = `
    <div class="flex items-start gap-3 p-3.5 rounded-2xl border shadow-xl backdrop-blur-md max-w-sm ${colors[type] || colors.info} transition-all duration-200 animate-in fade-in slide-in-from-top-2">
      <div class="flex-shrink-0 mt-0.5">${icons[type] || icons.info}</div>
      <div class="flex-1 text-xs">
        ${title ? `<p class="font-semibold mb-0.5">${title}</p>` : ''}
        <p class="leading-relaxed opacity-95">${message}</p>
      </div>
      <button onclick="state.toast = null; renderToast();" class="text-zinc-400 hover:text-zinc-600">
        <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg>
      </button>
    </div>
  `;
}

function openModal(htmlContent) {
  state.modal = htmlContent;
  renderModal();
}

function closeModal() {
  state.modal = null;
  renderModal();
}

function renderModal() {
  const container = document.getElementById('modal-container');
  if (!container) return;
  if (!state.modal) {
    container.innerHTML = '';
    container.classList.add('hidden');
    return;
  }
  container.classList.remove('hidden');
  container.innerHTML = `
    <div class="fixed inset-0 z-50 overflow-y-auto bg-black/30 backdrop-blur-sm flex items-center justify-center p-4">
      <div class="relative bg-white rounded-3xl shadow-2xl border border-zinc-200 max-w-xl w-full max-h-[90vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        ${state.modal}
      </div>
    </div>
  `;
}

// ==========================================
// Authentication & OTP Helpers
// ==========================================

async function loadOtpConfig(force = false) {
  if (state.otpConfig.loaded && !force) return state.otpConfig;
  try {
    const res = await fetch('/api/auth/otp-config').then(r => r.json());
    state.otpConfig = {
      loaded: true,
      otp_configured: Boolean(res.otp_configured),
      channels: res.channels || { email: false, sms: false },
      supported_channels: res.supported_channels || [],
      expiry_seconds: res.expiry_seconds || 300,
      resend_cooldown_seconds: res.resend_cooldown_seconds || 30,
      message: res.message || ''
    };
  } catch (e) {
    state.otpConfig.loaded = true;
  }
  return state.otpConfig;
}

function renderOtpMissingBannerHtml() {
  if (!state.otpConfig.loaded || state.otpConfig.otp_configured) return '';
  return `
    <div class="p-3 rounded-xl bg-amber-50/90 border border-amber-200 text-amber-900 text-[11px] space-y-1">
      <p class="font-bold">OTP Delivery Provider Not Configured</p>
      <p>No Email (SMTP) or SMS (Twilio) provider is configured on the server yet, so verification codes cannot be sent.</p>
      <p class="font-mono text-[10px] text-amber-800">
        Email: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM_EMAIL<br>
        SMS: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER
      </p>
    </div>
  `;
}

function getOtpCooldownRemaining(challenge) {
  if (!challenge || !challenge.cooldownUntil) return 0;
  return Math.max(0, Math.ceil((challenge.cooldownUntil - Date.now()) / 1000));
}

async function login(username, password) {
  state.authSubmitting = true;
  state.authError = null;
  renderApp();
  try {
    const res = await api('/auth/login', 'POST', { username, password });
    state.authSubmitting = false;
    if (res.otp_required && res.challenge_token) {
      state.staffOtpChallenge = {
        challenge_token: res.challenge_token,
        purpose: 'staff_login',
        channel: res.channel || 'email',
        message: res.message || 'Verification code sent.',
        cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
      };
      showToast('info', res.message || 'Enter the 6-digit OTP to finish signing in.');
      renderApp();
      return;
    }
    state.token = res.token;
    state.user = res.user;
    state.staffOtpChallenge = null;
    localStorage.setItem('stocksense_token', res.token);
    localStorage.setItem('stocksense_user', JSON.stringify(res.user));
    if (res.user && (res.user.role === 'admin' || res.user.role === 'staff')) {
      state.viewMode = 'app';
      if (window.location.pathname !== '/staff') {
        window.history.pushState(null, '', '/staff');
      }
      showToast('success', `Welcome, ${res.user.full_name}`, 'Signed In');
    } else {
      state.viewMode = 'store';
      if (window.location.pathname !== '/store') {
        window.history.pushState(null, '', '/store');
      }
      showToast('success', `Welcome, ${res.user.full_name}`, 'Customer Storefront');
    }
    renderApp();
  } catch (err) {
    state.authSubmitting = false;
    state.authError = err.message || 'Login failed';
    showToast('error', state.authError, 'Authentication Error');
    renderApp();
  }
}

async function registerUser(username, email, password, full_name, role = 'staff') {
  state.authSubmitting = true;
  state.authError = null;
  renderApp();
  try {
    const res = await api('/auth/register', 'POST', { username, email, password, full_name, role });
    state.authSubmitting = false;
    state.token = res.token;
    state.user = res.user;
    localStorage.setItem('stocksense_token', res.token);
    localStorage.setItem('stocksense_user', JSON.stringify(res.user));
    if (res.user && (res.user.role === 'admin' || res.user.role === 'staff')) {
      state.viewMode = 'app';
      if (window.location.pathname !== '/staff') {
        window.history.pushState(null, '', '/staff');
      }
      showToast('success', 'Staff account created!', 'Welcome to Quickstock');
    } else {
      state.viewMode = 'store';
      if (window.location.pathname !== '/store') {
        window.history.pushState(null, '', '/store');
      }
      showToast('success', 'Account created!', 'Welcome to Quickstock');
    }
    renderApp();
  } catch (err) {
    state.authSubmitting = false;
    state.authError = err.message || 'Registration failed';
    showToast('error', state.authError, 'Error');
    renderApp();
  }
}

function logout(notify = true) {
  if (state.token) {
    api('/auth/logout', 'POST').catch(() => {});
  }
  state.token = null;
  state.user = null;
  localStorage.removeItem('stocksense_token');
  localStorage.removeItem('stocksense_user');
  if (state.viewMode === 'app' || state.viewMode === 'staff_auth') {
    state.viewMode = 'landing';
    if (window.location.pathname !== '/') {
      window.history.pushState(null, '', '/');
    }
  }
  if (notify) showToast('info', 'Signed out successfully.');
  renderApp();
}

function switchTab(tab) {
  if (!isStaffAuthenticated()) {
    enterStaffPortal();
    return;
  }
  state.viewMode = 'app';
  state.activeTab = tab;
  renderApp();
}

function enterLandingView() {
  state.viewMode = 'landing';
  if (window.location.pathname !== '/') {
    window.history.pushState(null, '', '/');
  }
  renderApp();
}

function enterCustomerStore(tab = 'catalog') {
  state.viewMode = 'store';
  state.storeTab = tab;
  if (window.location.pathname !== '/store') {
    window.history.pushState(null, '', '/store');
  }
  renderApp();
}

function enterStaffPortal() {
  if (isStaffAuthenticated()) {
    state.viewMode = 'app';
  } else {
    state.viewMode = 'staff_auth';
    state.authMode = 'login';
  }
  if (window.location.pathname !== '/staff') {
    window.history.pushState(null, '', '/staff');
  }
  renderApp();
}

function exitCustomerStore() {
  enterStaffPortal();
}

window.addEventListener('popstate', () => {
  state.viewMode = resolveRouteViewMode();
  renderApp();
});

function setAuthMode(mode) {
  state.authMode = mode;
  state.authError = null;
  state.staffOtpChallenge = null;
  renderApp();
}

function setStaffLoginViaOtp(useOtp) {
  state.staffLoginViaOtp = Boolean(useOtp);
  state.authError = null;
  state.staffOtpChallenge = null;
  renderApp();
}

// ==========================================
// Top-Level Render Dispatcher
// ==========================================

async function renderApp() {
  const root = document.getElementById('app');
  if (!root) return;

  if (state.viewMode === 'store') {
    await renderCustomerStoreView(root);
    return;
  }

  if (!isStaffAuthenticated()) {
    if (state.viewMode === 'staff_auth') {
      await loadOtpConfig();
      root.innerHTML = renderAuthView();
    } else {
      root.innerHTML = renderLandingView();
    }
    return;
  }

  try {
    const [notifs, ordersMeta] = await Promise.all([
      api('/notifications?unread=true'),
      api('/orders?status=pending').catch(() => ({ pending_count: 0 }))
    ]);
    if (!isStaffAuthenticated()) return;
    state.unreadAlertsCount = notifs.notifications.length;
    state.notifications = notifs.notifications;
    state.pendingOrdersCount = ordersMeta.pending_count || 0;
  } catch (e) {
    if (!isStaffAuthenticated()) return;
  }

  root.innerHTML = `
    <div id="toast-container" class="fixed top-5 right-5 z-50 flex flex-col gap-2"></div>
    <div id="modal-container" class="hidden"></div>

    <div class="flex h-screen bg-[#FAFAFA] overflow-hidden font-sans">
      ${renderSidebar()}

      <div class="flex-1 flex flex-col min-w-0 overflow-hidden">
        ${renderHeader()}

        <main class="flex-1 overflow-y-auto p-4 md:p-6 lg:p-8 bg-[#FAFAFA]" id="page-content">
          <div class="max-w-7xl mx-auto">
            <div id="tab-loading" class="hidden text-center py-12">
              <div class="w-8 h-8 border-2 border-zinc-900 border-t-transparent rounded-full animate-spin mx-auto mb-2.5"></div>
              <p class="text-zinc-500 text-xs">Loading module data...</p>
            </div>
            <div id="tab-container"></div>
          </div>
        </main>
      </div>
    </div>
  `;

  loadActiveTabContent();
}

// ==========================================
// Minimal Aesthetic Sidebar (Warm Espresso / Beige Theme)
// ==========================================

function renderSidebar() {
  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M4 6a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2H6a2 2 0 01-2-2V6zM14 6a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2h-2a2 2 0 01-2-2V6zM4 16a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2H6a2 2 0 01-2-2v-2zM14 16a2 2 0 012-2h2a2 2 0 012 2v2a2 2 0 01-2 2h-2a2 2 0 01-2-2v-2z"/>` },
    { id: 'products', label: 'Products', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"/>` },
    { id: 'inventory', label: 'Inventory (Stock)', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-3 7h3m-3 4h3m-6-4h.01M9 16h.01"/>` },
    { id: 'sales', label: 'Sales Counter (POS)', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M3 3h2l.4 2M7 13h10l4-8H5.4M7 13L5.4 5M7 13l-2.293 2.293c-.63.63-.184 1.707.707 1.707H17m0 0a2 2 0 100 4 2 2 0 000-4zm-8 2a2 2 0 11-4 0 2 2 0 014 0z"/>` },
    { id: 'orders', label: 'Online Orders', badgeCount: state.pendingOrdersCount, icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"/>` },
    { id: 'purchases', label: 'Purchases (Orders)', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z"/>` },
    { id: 'suppliers', label: 'Suppliers (Vendors)', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"/>` },
    { id: 'forecasting', label: 'ML Forecasting', badge: 'AI', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6"/>` },
    { id: 'recommendations', label: 'Purchase Planning', badge: 'Auto', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"/>` },
    { id: 'alerts', label: 'Stock Alerts', badgeCount: state.unreadAlertsCount, icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"/>` },
    { id: 'analytics', label: 'Reports & Analytics', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"/>` },
    { id: 'settings', label: 'Settings & Import', icon: `<path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/>` },
  ];

  return `
    <aside class="w-64 bg-white text-zinc-700 flex flex-col flex-shrink-0 z-20 shadow-xs border-r border-zinc-200">
      <div class="h-16 flex items-center justify-between px-5 border-b border-zinc-200 bg-white">
        <div class="flex items-center gap-2.5">
          <div class="w-8 h-8 rounded-lg bg-zinc-900 flex items-center justify-center text-white font-bold text-sm shadow-xs">
            Q
          </div>
          <div>
            <span class="font-bold text-zinc-900 text-base tracking-tight">Quickstock</span>
          </div>
        </div>
      </div>

      <div class="flex-1 py-4 px-3 overflow-y-auto space-y-1">
        <p class="px-3 text-[10px] font-bold text-zinc-400 uppercase tracking-wider mb-2">Operations</p>
        ${navItems.map(item => {
          const isActive = state.activeTab === item.id;
          return `
            <button onclick="switchTab('${item.id}')"
              class="w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs font-medium transition-all duration-150 ${
                isActive 
                  ? 'bg-zinc-900 text-white font-semibold shadow-xs' 
                  : 'hover:bg-zinc-100 hover:text-zinc-900 text-zinc-600'
              }">
              <div class="flex items-center gap-2.5">
                <svg class="w-4 h-4 ${isActive ? 'text-white' : 'text-zinc-400'}" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  ${item.icon}
                </svg>
                <span>${item.label}</span>
              </div>
              ${item.badge ? `
                <span class="text-[9px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded ${
                  isActive ? 'bg-zinc-800 text-zinc-200 border border-zinc-700' : 'bg-zinc-100 text-zinc-600 border border-zinc-200'
                }">
                  ${item.badge}
                </span>
              ` : ''}
              ${item.badgeCount && item.badgeCount > 0 ? `
                <span class="text-[10px] px-1.5 py-0.5 rounded-full font-bold bg-rose-500 text-white">
                  ${item.badgeCount}
                </span>
              ` : ''}
            </button>
          `;
        }).join('')}
      </div>

      <div class="p-3 border-t border-zinc-200 bg-zinc-50 space-y-2">
        <button onclick="enterCustomerStore('catalog')"
          class="w-full flex items-center justify-between px-3 py-2 rounded-xl bg-white hover:bg-zinc-100 text-zinc-700 border border-zinc-200 text-xs font-semibold transition-colors">
          <span>Customer Storefront</span>
          <span class="text-zinc-400">↗</span>
        </button>
        <div class="flex items-center justify-between p-2 rounded-xl bg-white border border-zinc-200 shadow-xs">
          <div class="flex items-center gap-2.5 min-w-0">
            <div class="w-8 h-8 rounded-full bg-zinc-100 text-zinc-800 flex items-center justify-center font-bold text-xs border border-zinc-200">
              ${(state.user.full_name || 'U').charAt(0)}
            </div>
            <div class="min-w-0">
              <p class="text-xs font-semibold text-zinc-900 truncate">${state.user.full_name}</p>
              <div class="flex items-center gap-1">
                <span class="inline-block w-1.5 h-1.5 rounded-full ${state.user.role === 'admin' ? 'bg-zinc-900' : 'bg-emerald-500'}"></span>
                <span class="text-[10px] uppercase tracking-wider font-semibold text-zinc-500">${state.user.role}</span>
              </div>
            </div>
          </div>
          <button onclick="logout()" title="Sign Out" class="p-1.5 text-zinc-400 hover:text-rose-600 hover:bg-zinc-100 rounded-lg transition-colors">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"/>
            </svg>
          </button>
        </div>
      </div>
    </aside>
  `;
}

function renderHeader() {
  const titles = {
    dashboard: { title: '', sub: '' },
    products: { title: 'Product Catalog & AI Thresholds', sub: 'Daily retail essentials with AI-predicted reorder points and safety buffers' },
    inventory: { title: 'Inventory Valuation & Live Stock', sub: 'Physical unit balance, wholesale cost valuation, and gross margin' },
    sales: { title: 'Sales Counter (POS)', sub: 'Fast customer billing, auto stock deduction, and cash receipts' },
    orders: { title: 'Customer Online Orders', sub: 'Manage incoming online customer orders, fulfillment statuses, and stock allocations' },
    purchases: { title: 'Procurement & Purchase Orders', sub: 'Wholesale order lifecycle and incoming delivery tracking' },
    suppliers: { title: 'Suppliers & Vendor Management', sub: 'Vendor profiles, contact channels, and delivery lead times' },
    forecasting: { title: 'ML Demand Forecasting & Threshold Engine', sub: 'Ridge Regression trained on 60-day sales with AI-predicted safety buffers' },
    recommendations: { title: 'Intelligent Purchase Planning', sub: 'Automated order suggestions based on daily sales velocity and AI safety stocks' },
    alerts: { title: 'Stock Alerts & Shortage Warnings', sub: 'Immediate alerts for out-of-stock items and reorder thresholds' },
    analytics: { title: 'Business Reports & CSV Exports', sub: 'Revenue performance in INR (₹) and data exports' },
    settings: { title: 'Settings & Batch Sales Import', sub: 'Account credentials and historical sales CSV import' },
  };

  const current = titles[state.activeTab] || { title: '', sub: '' };

  return `
    <header class="h-16 bg-white border-b border-zinc-200 px-6 flex items-center justify-between flex-shrink-0 z-10 shadow-sm">
      <div>
        ${current.title ? `<h1 class="text-base font-bold text-zinc-900 tracking-tight leading-none">${current.title}</h1>` : ''}
        ${current.sub ? `<p class="text-xs text-zinc-500 mt-1">${current.sub}</p>` : ''}
      </div>

      <div class="flex items-center gap-3">
        <div class="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-zinc-100 text-zinc-800 text-xs font-medium border border-zinc-200 whitespace-nowrap">
          <span class="w-1.5 h-1.5 rounded-full bg-zinc-900 animate-pulse"></span>
          <span>INR (₹)</span>
        </div>

        <button onclick="switchTab('alerts')" class="relative p-2 text-zinc-500 hover:text-zinc-900 hover:bg-zinc-100 rounded-xl transition-colors">
          <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"/>
          </svg>
          ${state.unreadAlertsCount > 0 ? `
            <span class="absolute top-1 right-1 w-3.5 h-3.5 bg-rose-500 text-white rounded-full text-[9px] font-bold flex items-center justify-center animate-bounce">
              ${state.unreadAlertsCount}
            </span>
          ` : ''}
        </button>

        <div class="hidden lg:block text-right border-l pl-3 border-zinc-200">
          <p class="text-xs font-semibold text-zinc-800">${new Date().toLocaleDateString('en-IN', { weekday: 'short', month: 'short', day: 'numeric' })}</p>
          <p class="text-[10px] text-zinc-400 font-mono">Quickstock</p>
        </div>
      </div>
    </header>
  `;
}

// ==========================================
// Dynamic Page Content Loader
// ==========================================

async function loadActiveTabContent() {
  const container = document.getElementById('tab-container');
  const loading = document.getElementById('tab-loading');
  if (!container) return;

  container.innerHTML = '';
  if (loading) loading.classList.remove('hidden');

  Object.values(state.chartInstances).forEach(c => {
    if (c && typeof c.destroy === 'function') c.destroy();
  });
  state.chartInstances = {};

  try {
    switch (state.activeTab) {
      case 'dashboard':
        await renderDashboardTab(container);
        break;
      case 'products':
        await renderProductsTab(container);
        break;
      case 'inventory':
        await renderInventoryTab(container);
        break;
      case 'sales':
        await renderSalesTab(container);
        break;
      case 'orders':
        await renderOrdersTab(container);
        break;
      case 'purchases':
        await renderPurchasesTab(container);
        break;
      case 'suppliers':
        await renderSuppliersTab(container);
        break;
      case 'forecasting':
        await renderForecastingTab(container);
        break;
      case 'recommendations':
        await renderRecommendationsTab(container);
        break;
      case 'alerts':
        await renderAlertsTab(container);
        break;
      case 'analytics':
        await renderAnalyticsTab(container);
        break;
      case 'settings':
        await renderSettingsTab(container);
        break;
      default:
        container.innerHTML = `<p class="text-zinc-400 text-xs">Unknown page module.</p>`;
    }
  } catch (err) {
    container.innerHTML = `
      <div class="p-6 bg-rose-50 border border-rose-200 rounded-2xl text-rose-800 text-xs">
        <h3 class="font-bold text-sm mb-1">Failed to load ${state.activeTab}</h3>
        <p>${err.message}</p>
        <button onclick="loadActiveTabContent()" class="mt-3 px-3 py-1.5 bg-rose-600 text-white rounded-lg font-medium">Retry</button>
      </div>
    `;
  } finally {
    if (loading) loading.classList.add('hidden');
  }
}

// =========================================================================
// MODULE 1: DASHBOARD
// =========================================================================

async function renderDashboardTab(container) {
  const data = await api('/dashboard');
  const kpis = data.kpis;

  container.innerHTML = `
    <!-- Top KPI Grid -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex items-center justify-between">
        <div>
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Total Products</p>
          <h3 class="text-2xl font-bold text-zinc-900 mt-1">${kpis.total_products} <span class="text-xs font-normal text-zinc-400">Items</span></h3>
          <p class="text-xs text-zinc-400 mt-0.5">${kpis.total_inventory_units.toLocaleString()} total units in stock</p>
        </div>
        <div class="w-11 h-11 rounded-xl bg-zinc-100 text-zinc-600 flex items-center justify-center font-bold text-sm">
          10
        </div>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex items-center justify-between gap-3">
        <div class="min-w-0">
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">30-Day Sales Revenue</p>
          <h3 class="text-xl xl:text-2xl font-bold text-emerald-600 mt-1 truncate">₹${Number(kpis.total_sales_revenue).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</h3>
          <p class="text-xs text-zinc-400 mt-0.5">${kpis.total_sales_transactions} transactions (Model trained on 60d)</p>
        </div>
        <div class="w-11 h-11 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center font-bold text-lg flex-shrink-0">
          ₹
        </div>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex items-center justify-between cursor-pointer hover:border-amber-300 transition-colors" onclick="switchTab('alerts')">
        <div>
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Low Stock Items</p>
          <h3 class="text-2xl font-bold text-amber-600 mt-1">${kpis.low_stock_count}</h3>
          <p class="text-xs text-zinc-400 mt-0.5">Below threshold</p>
        </div>
        <div class="w-11 h-11 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center">
          <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"/></svg>
        </div>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex items-center justify-between cursor-pointer hover:border-rose-300 transition-colors" onclick="switchTab('recommendations')">
        <div>
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Stockouts / Reorders</p>
          <h3 class="text-2xl font-bold text-rose-600 mt-1">${kpis.out_of_stock_count} / ${kpis.reorder_required_count}</h3>
          <p class="text-xs text-zinc-400 mt-0.5">Purchase order needed</p>
        </div>
        <div class="w-11 h-11 rounded-xl bg-rose-50 text-rose-600 flex items-center justify-center">
          <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M18.364 18.364A9 9 0 005.636 5.636m12.728 12.728A9 9 0 015.636 5.636m12.728 12.728L5.636 5.636"/></svg>
        </div>
      </div>
    </div>

    <!-- Charts -->
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
      <div class="lg:col-span-2 bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between mb-4">
          <div>
            <h3 class="text-sm font-bold text-zinc-900">30-Day Sales Trend (₹)</h3>
            <p class="text-xs text-zinc-400">Daily transaction total over past 30 days</p>
          </div>
          <span class="text-xs font-semibold text-zinc-600 bg-zinc-100 px-2.5 py-1 rounded-full">Daily Trend</span>
        </div>
        <div class="h-64">
          <canvas id="chart-sales-trend"></canvas>
        </div>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col">
        <div class="flex items-center justify-between mb-2">
          <h3 class="text-sm font-bold text-zinc-900">Inventory Status</h3>
          <span class="text-xs text-zinc-400">10 Items</span>
        </div>
        <div class="flex-1 flex items-center justify-center relative">
          <div class="w-52 h-52">
            <canvas id="chart-stock-status"></canvas>
          </div>
        </div>
        <div class="grid grid-cols-3 gap-2 pt-3 border-t border-zinc-100 text-center text-xs">
          <div>
            <span class="text-zinc-400 block text-[11px]">In Stock</span>
            <span class="font-bold text-emerald-600">${data.stock_status.optimal_stock || 0}</span>
          </div>
          <div>
            <span class="text-zinc-400 block text-[11px]">Low Stock</span>
            <span class="font-bold text-amber-600">${data.stock_status.low_stock || 0}</span>
          </div>
          <div>
            <span class="text-zinc-400 block text-[11px]">Out of Stock</span>
            <span class="font-bold text-rose-600">${data.stock_status.out_of_stock || 0}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Top Products & Category Breakdown -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between mb-4">
          <h3 class="text-sm font-bold text-zinc-900">Top-Selling Products</h3>
          <button onclick="switchTab('analytics')" class="text-xs text-zinc-900 hover:underline font-semibold font-medium">All Reports →</button>
        </div>
        <div class="divide-y divide-zinc-100">
          ${data.top_selling.map((item, idx) => `
            <div class="py-2.5 flex items-center justify-between">
              <div class="flex items-center gap-3">
                <span class="w-5 h-5 rounded-full bg-zinc-100 text-zinc-600 font-bold text-[11px] flex items-center justify-center">${idx + 1}</span>
                <div>
                  <p class="text-xs font-semibold text-zinc-900">${item.name}</p>
                  <p class="text-[10px] text-zinc-400 font-mono">${item.sku}</p>
                </div>
              </div>
              <div class="text-right">
                <p class="text-xs font-bold text-zinc-900">₹${Number(item.total_sales).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</p>
                <p class="text-[10px] text-zinc-400">${item.units_sold} units</p>
              </div>
            </div>
          `).join('')}
        </div>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between mb-4">
          <h3 class="text-sm font-bold text-zinc-900">Inventory Units by Category</h3>
          <span class="text-xs text-zinc-400">Total Units</span>
        </div>
        <div class="h-64">
          <canvas id="chart-category-dist"></canvas>
        </div>
      </div>
    </div>
  `;

  if (window.Chart) {
    const ctxTrend = document.getElementById('chart-sales-trend')?.getContext('2d');
    if (ctxTrend) {
      state.chartInstances.trend = new Chart(ctxTrend, {
        type: 'line',
        data: {
          labels: data.sales_trend.map(d => d.date.slice(5)),
          datasets: [{
            label: 'Daily Revenue (₹)',
            data: data.sales_trend.map(d => d.revenue),
            borderColor: '#059669',
            backgroundColor: 'rgba(5, 150, 105, 0.08)',
            borderWidth: 2,
            tension: 0.3,
            fill: true,
            pointRadius: 2.5
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { grid: { display: false } },
            y: { grid: { color: '#F4F4F5' }, ticks: { callback: v => '₹' + v } }
          }
        }
      });
    }

    const ctxStock = document.getElementById('chart-stock-status')?.getContext('2d');
    if (ctxStock) {
      state.chartInstances.stock = new Chart(ctxStock, {
        type: 'doughnut',
        data: {
          labels: ['In Stock', 'Low Stock', 'Out of Stock'],
          datasets: [{
            data: [
              data.stock_status.optimal_stock || 0,
              data.stock_status.low_stock || 0,
              data.stock_status.out_of_stock || 0
            ],
            backgroundColor: ['#10b981', '#f59e0b', '#ef4444'],
            borderWidth: 2,
            borderColor: '#ffffff'
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          cutout: '72%'
        }
      });
    }

    const ctxCat = document.getElementById('chart-category-dist')?.getContext('2d');
    if (ctxCat) {
      state.chartInstances.cat = new Chart(ctxCat, {
        type: 'bar',
        data: {
          labels: data.category_distribution.map(c => c.name),
          datasets: [{
            label: 'Stock Units',
            data: data.category_distribution.map(c => c.stock_count),
            backgroundColor: '#18181B',
            borderRadius: 6
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { grid: { display: false } },
            y: { grid: { color: '#F4F4F5' } }
          }
        }
      });
    }
  }
}

// =========================================================================
// MODULE 2: PRODUCT MANAGEMENT
// =========================================================================

async function renderProductsTab(container) {
  const [prodsData, catsData, supsData] = await Promise.all([
    api('/products'),
    api('/categories'),
    api('/suppliers')
  ]);

  state.products = prodsData.products;
  state.categories = catsData.categories;
  state.suppliers = supsData.suppliers;

  container.innerHTML = `
    <!-- AI Thresholds Explanatory Banner -->
    <div class="bg-zinc-50 border border-zinc-200 rounded-2xl p-3.5 mb-5 flex items-center justify-between text-xs text-zinc-600">
      <div class="flex items-center gap-2.5">
        <span class="w-2 h-2 rounded-full bg-zinc-900 animate-pulse"></span>
        <span><strong>Autonomous AI Inventory Control:</strong> Minimum Reorder Thresholds (ROP) and Safety Buffers (SS) are automatically predicted by the Machine Learning model from 60 days of sales demand variance (σ) and vendor lead times. No manual threshold guessing is needed.</span>
      </div>
      <button onclick="switchTab('forecasting')" class="px-2.5 py-1 bg-white border border-zinc-300 text-zinc-800 font-semibold rounded-lg hover:bg-zinc-50 transition-colors whitespace-nowrap">
        View AI Analysis
      </button>
    </div>

    <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm mb-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
      <div class="flex flex-1 items-center gap-3">
        <div class="relative flex-1 max-w-sm">
          <svg class="w-4 h-4 text-zinc-400 absolute left-3 top-2.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
          <input type="text" id="prod-search" placeholder="Search Milk, Rice, Water, Biscuits..."
            oninput="filterProductsTable()"
            class="w-full pl-9 pr-3 py-1.5 text-xs rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
        </div>

        <select id="prod-cat-filter" onchange="filterProductsTable()"
          class="text-xs py-1.5 px-3 rounded-xl border border-zinc-200 bg-white">
          <option value="">All Categories</option>
          ${state.categories.map(c => `<option value="${c.name}">${c.name}</option>`).join('')}
        </select>

        <select id="prod-stock-filter" onchange="filterProductsTable()"
          class="text-xs py-1.5 px-3 rounded-xl border border-zinc-200 bg-white">
          <option value="">All Stock Levels</option>
          <option value="In Stock">In Stock</option>
          <option value="Low Stock">Low Stock</option>
          <option value="Out of Stock">Out of Stock</option>
        </select>
      </div>

      ${state.user.role === 'admin' ? `
        <button onclick="openAddProductModal()"
          class="px-3.5 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-sm flex items-center gap-1.5 transition-colors">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/></svg>
          <span>Add Product</span>
        </button>
      ` : ''}
    </div>

    <div class="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs" id="products-table">
          <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b border-zinc-200">
            <tr>
              <th class="py-3 px-4">SKU</th>
              <th class="py-3 px-4">Item Name</th>
              <th class="py-3 px-4">Category</th>
              <th class="py-3 px-4 text-right">Selling Price (₹)</th>
              <th class="py-3 px-4 text-right">Cost (₹)</th>
              <th class="py-3 px-4 text-right">Stock Units</th>
              <th class="py-3 px-4 text-center">Min Threshold (AI ROP)</th>
              <th class="py-3 px-4 text-center">Safety Buffer (AI)</th>
              <th class="py-3 px-4 text-center">Status</th>
              <th class="py-3 px-4">Supplier</th>
              <th class="py-3 px-4 text-right">Actions</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-100" id="products-tbody">
            ${renderProductsRows(state.products)}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderProductsRows(items) {
  if (!items || items.length === 0) {
    return `<tr><td colspan="9" class="text-center py-8 text-zinc-400">No products matching criteria.</td></tr>`;
  }

  return items.map(p => {
    let badgeClass = 'badge-success';
    if (p.stock_status === 'Out of Stock') badgeClass = 'badge-critical';
    else if (p.stock_status === 'Low Stock') badgeClass = 'badge-warning';

    return `
      <tr class="hover:bg-zinc-50/80 transition-colors">
        <td class="py-3 px-4 font-mono font-semibold text-zinc-900 text-[11px]">${p.sku}</td>
        <td class="py-3 px-4 font-semibold text-zinc-900">${p.name}</td>
        <td class="py-3 px-4 text-zinc-600">${p.category_name || '-'}</td>
        <td class="py-3 px-4 text-right font-bold text-zinc-900">₹${Number(p.selling_price).toFixed(2)}</td>
        <td class="py-3 px-4 text-right text-zinc-500">₹${Number(p.purchase_cost).toFixed(2)}</td>
        <td class="py-3 px-4 text-right font-bold ${p.current_stock === 0 ? 'text-rose-600' : (p.current_stock <= p.min_stock ? 'text-amber-600' : 'text-zinc-900')}">
          ${p.current_stock}
        </td>
        <td class="py-3 px-4 text-center">
          <span class="font-semibold text-zinc-900">${p.min_stock}</span>
          <span class="ml-1 text-[9px] font-mono px-1 py-0.5 rounded bg-zinc-50 text-zinc-900 border border-zinc-200" title="Auto-predicted by ML">AI ROP</span>
        </td>
        <td class="py-3 px-4 text-center">
          <span class="font-semibold text-zinc-900">${p.safety_stock}</span>
          <span class="ml-1 text-[9px] font-mono px-1 py-0.5 rounded bg-emerald-50 text-emerald-600 border border-emerald-200" title="Dynamic buffer: 1.65 × σ × √L">AI Buffer</span>
        </td>
        <td class="py-3 px-4 text-center">
          <span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${badgeClass}">
            ${p.stock_status}
          </span>
        </td>
        <td class="py-3 px-4 text-zinc-600 text-[11px]">
          ${p.supplier_name || 'Wholesale Depot'} (${p.supplier_lead_time_days || 2}d)
        </td>
        <td class="py-3 px-4 text-right space-x-1">
          <button onclick="viewProductDetail(${p.id})" title="Details" class="p-1 text-zinc-400 hover:text-zinc-900">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/></svg>
          </button>
          ${state.user.role === 'admin' ? `
            <button onclick="deleteProductConfirm(${p.id}, '${p.name}')" title="Delete" class="p-1 text-zinc-400 hover:text-rose-600">
              <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
            </button>
          ` : ''}
        </td>
      </tr>
    `;
  }).join('');
}

function filterProductsTable() {
  const search = document.getElementById('prod-search')?.value.toLowerCase() || '';
  const cat = document.getElementById('prod-cat-filter')?.value || '';
  const stock = document.getElementById('prod-stock-filter')?.value || '';

  const filtered = state.products.filter(p => {
    const matchesSearch = !search || p.name.toLowerCase().includes(search) || p.sku.toLowerCase().includes(search);
    const matchesCat = !cat || p.category_name === cat;
    const matchesStock = !stock || p.stock_status === stock;
    return matchesSearch && matchesCat && matchesStock;
  });

  const tbody = document.getElementById('products-tbody');
  if (tbody) tbody.innerHTML = renderProductsRows(filtered);
}

function openAddProductModal() {
  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <h3 class="font-bold text-base text-zinc-900">Add Product</h3>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <form onsubmit="handleCreateProduct(event)" class="p-5 space-y-3.5 overflow-y-auto">
      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">SKU *</label>
          <input type="text" id="m-sku" required placeholder="SKU-NEW-01" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Product Name *</label>
          <input type="text" id="m-name" required placeholder="Product Name" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Category *</label>
          <select id="m-cat" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white">
            ${state.categories.map(c => `<option value="${c.id}">${c.name}</option>`).join('')}
          </select>
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Supplier</label>
          <select id="m-sup" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white">
            ${state.suppliers.map(s => `<option value="${s.id}">${s.name} (${s.lead_time_days}d lead)</option>`).join('')}
          </select>
        </div>
      </div>

      <div class="grid grid-cols-3 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Price (₹) *</label>
          <input type="number" step="0.50" min="0" id="m-price" required placeholder="60.00" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Cost (₹) *</label>
          <input type="number" step="0.50" min="0" id="m-cost" required placeholder="48.00" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Initial Stock</label>
          <input type="number" min="0" id="m-stock" value="30" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
      </div>

      <div class="grid grid-cols-3 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Min Threshold</label>
          <input type="number" min="0" id="m-min" value="15" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Safety Buffer</label>
          <input type="number" min="0" id="m-safety" value="20" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Lead Time (Days)</label>
          <input type="number" min="1" id="m-lead" value="2" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
      </div>

      <div class="p-2.5 rounded-xl bg-zinc-50 border border-zinc-200 text-[11px] text-zinc-800 flex items-center gap-2">
        <span>🤖</span>
        <span><strong>Autonomous AI Optimization:</strong> Once daily sales are recorded, Quickstock's Machine Learning model automatically recalculates and optimizes the Min Threshold & Safety Buffer from 60-day demand variance.</span>
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t border-zinc-100">
        <button type="button" onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button type="submit" class="px-4 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs">Save Product</button>
      </div>
    </form>
  `);
}

async function handleCreateProduct(e) {
  e.preventDefault();
  const body = {
    sku: document.getElementById('m-sku').value,
    name: document.getElementById('m-name').value,
    category_id: parseInt(document.getElementById('m-cat').value),
    supplier_id: parseInt(document.getElementById('m-sup').value),
    selling_price: parseFloat(document.getElementById('m-price').value),
    purchase_cost: parseFloat(document.getElementById('m-cost').value),
    current_stock: parseInt(document.getElementById('m-stock').value),
    min_stock: parseInt(document.getElementById('m-min').value),
    safety_stock: parseInt(document.getElementById('m-safety').value),
    supplier_lead_time_days: parseInt(document.getElementById('m-lead').value),
    description: ''
  };

  try {
    await api('/products', 'POST', body);
    closeModal();
    showToast('success', `Product ${body.name} added!`);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function viewProductDetail(prodId) {
  const data = await api(`/products/${prodId}`);
  const p = data.product;

  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <div>
        <span class="text-[10px] font-mono font-semibold text-zinc-900">${p.sku}</span>
        <h3 class="font-bold text-base text-zinc-900">${p.name}</h3>
      </div>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <div class="p-5 space-y-4">
      <div class="grid grid-cols-4 gap-2 text-center text-xs">
        <div class="p-2.5 bg-zinc-50 rounded-xl border border-zinc-100">
          <p class="text-zinc-400 text-[10px]">Stock</p>
          <p class="text-base font-bold text-zinc-900">${p.current_stock}</p>
        </div>
        <div class="p-2.5 bg-zinc-50 rounded-xl border border-zinc-100">
          <p class="text-zinc-400 text-[10px]">Price (₹)</p>
          <p class="text-base font-bold text-emerald-600">₹${Number(p.selling_price).toFixed(2)}</p>
        </div>
        <div class="p-2.5 bg-zinc-50 rounded-xl border border-zinc-100">
          <p class="text-zinc-400 text-[10px]">Sold</p>
          <p class="text-base font-bold text-zinc-900">${p.sales_summary.units_sold || 0}</p>
        </div>
        <div class="p-2.5 bg-zinc-50 rounded-xl border border-zinc-100">
          <p class="text-zinc-400 text-[10px]">Revenue (₹)</p>
          <p class="text-base font-bold text-zinc-900">₹${Number(p.sales_summary.revenue || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</p>
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3 text-xs bg-zinc-50 p-3.5 rounded-xl border border-zinc-100">
        <div>
          <p class="text-zinc-400">Category: <span class="font-semibold text-zinc-600">${p.category_name}</span></p>
          <p class="text-zinc-400 mt-1">Distributor: <span class="font-semibold text-zinc-600">${p.supplier_name || 'N/A'}</span></p>
          <p class="text-zinc-400 mt-1">Lead Time: <span class="font-semibold text-zinc-600">${p.supplier_lead_time_days} Days</span></p>
        </div>
        <div>
          <p class="text-zinc-400">Min Threshold: <span class="font-semibold text-zinc-600">${p.min_stock} units</span></p>
          <p class="text-zinc-400 mt-1">Safety Buffer: <span class="font-semibold text-zinc-600">${p.safety_stock} units</span></p>
          <p class="text-zinc-400 mt-1">Cost Price: <span class="font-semibold text-zinc-600">₹${Number(p.purchase_cost).toFixed(2)}</span></p>
        </div>
      </div>

      <div class="pt-2 flex justify-end">
        <button onclick="closeModal()" class="px-4 py-1.5 bg-zinc-900 text-white rounded-xl text-xs font-semibold">Close</button>
      </div>
    </div>
  `);
}

function deleteProductConfirm(prodId, prodName) {
  openModal(`
    <div class="p-6 text-center">
      <h3 class="font-bold text-base text-zinc-900 mb-1">Delete Product</h3>
      <p class="text-xs text-zinc-600 mb-5">Remove <span class="font-bold">${prodName}</span> from inventory?</p>
      <div class="flex justify-center gap-2">
        <button onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button onclick="executeDeleteProduct(${prodId})" class="px-4 py-1.5 bg-rose-600 hover:bg-rose-700 text-white font-semibold rounded-xl text-xs">Delete</button>
      </div>
    </div>
  `);
}

async function executeDeleteProduct(prodId) {
  try {
    await api(`/products/${prodId}`, 'DELETE');
    closeModal();
    showToast('info', 'Product removed');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// MODULE 3: INVENTORY MANAGEMENT
// =========================================================================

async function renderInventoryTab(container) {
  const [invData, txData] = await Promise.all([
    api('/inventory'),
    api('/inventory/transactions')
  ]);

  const valuation = invData.valuation;
  const items = invData.inventory;

  container.innerHTML = `
    <!-- Inventory Valuation Metrics -->
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Total Stock Cost Value (₹)</p>
        <h3 class="text-2xl font-bold text-zinc-900 mt-1">₹${Number(valuation.total_cost_value).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</h3>
        <p class="text-xs text-zinc-400 mt-0.5">Wholesale inventory capital</p>
      </div>
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Total Retail Valuation (₹)</p>
        <h3 class="text-2xl font-bold text-zinc-900 mt-1">₹${Number(valuation.total_retail_value).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</h3>
        <p class="text-xs text-zinc-400 mt-0.5">Potential sales value</p>
      </div>
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Potential Gross Profit (₹)</p>
        <h3 class="text-2xl font-bold text-emerald-600 mt-1">₹${Number(valuation.potential_profit).toLocaleString('en-IN', { minimumFractionDigits: 2 })}</h3>
        <p class="text-xs text-zinc-400 mt-0.5">${((valuation.potential_profit / (valuation.total_retail_value || 1)) * 100).toFixed(1)}% gross margin</p>
      </div>
    </div>

    <!-- Stock Table -->
    <div class="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden mb-6">
      <div class="p-4 border-b border-zinc-100 flex items-center justify-between">
        <h3 class="font-bold text-zinc-900 text-xs">Current Stock Balances</h3>
        <button onclick="exportInventoryCSV()" class="text-xs text-zinc-900 hover:underline font-semibold font-semibold flex items-center gap-1">
          Export Stock CSV
        </button>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b">
            <tr>
              <th class="py-3 px-4">Item / SKU</th>
              <th class="py-3 px-4">Category</th>
              <th class="py-3 px-4 text-right">Cost (₹)</th>
              <th class="py-3 px-4 text-right">Price (₹)</th>
              <th class="py-3 px-4 text-right">Stock</th>
              <th class="py-3 px-4 text-right">Total Cost (₹)</th>
              <th class="py-3 px-4 text-center">Status</th>
              <th class="py-3 px-4 text-right">Adjust</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-100">
            ${items.map(it => `
              <tr class="hover:bg-zinc-50">
                <td class="py-3 px-4">
                  <p class="font-semibold text-zinc-900">${it.name}</p>
                  <p class="text-[10px] font-mono text-zinc-900">${it.sku}</p>
                </td>
                <td class="py-3 px-4 text-zinc-600">${it.category_name}</td>
                <td class="py-3 px-4 text-right text-zinc-600">₹${Number(it.purchase_cost).toFixed(2)}</td>
                <td class="py-3 px-4 text-right text-zinc-900 font-semibold">₹${Number(it.selling_price).toFixed(2)}</td>
                <td class="py-3 px-4 text-right font-bold ${it.current_stock === 0 ? 'text-rose-600' : (it.current_stock <= it.min_stock ? 'text-amber-600' : 'text-zinc-900')}">
                  ${it.current_stock}
                </td>
                <td class="py-3 px-4 text-right font-semibold text-zinc-600">₹${Number(it.stock_cost_value).toFixed(2)}</td>
                <td class="py-3 px-4 text-center">
                  <span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                    it.current_stock === 0 ? 'badge-critical' : (it.current_stock <= it.min_stock ? 'badge-warning' : 'badge-success')
                  }">
                    ${it.stock_level_status.replace('_', ' ')}
                  </span>
                </td>
                <td class="py-3 px-4 text-right">
                  <button onclick="openStockAdjustmentModal(${it.id}, '${it.name}', ${it.current_stock})"
                    class="px-2.5 py-1 bg-zinc-100 hover:bg-zinc-50 hover:text-zinc-900 text-zinc-600 font-medium rounded-lg text-[11px] transition-colors">
                    Adjust
                  </button>
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function openStockAdjustmentModal(prodId, prodName, curStock) {
  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <div>
        <h3 class="font-bold text-base text-zinc-900">Stock Adjustment</h3>
        <p class="text-xs text-zinc-500">${prodName} (Current: ${curStock})</p>
      </div>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <form onsubmit="handleAdjustStock(event, ${prodId})" class="p-5 space-y-3">
      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Reason *</label>
        <select id="adj-type" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white">
          <option value="manual_addition">Stock Addition (+ Restock/Found)</option>
          <option value="manual_reduction">Stock Reduction (- Spillage/Loss)</option>
          <option value="damage">Damaged Goods (- Loss)</option>
          <option value="return">Customer Return (+ Restock)</option>
          <option value="audit_correction">Physical Count Correction</option>
        </select>
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Quantity (+ to add, - to deduct) *</label>
        <input type="number" id="adj-qty" required placeholder="e.g. 10 or -5" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Notes</label>
        <input type="text" id="adj-notes" required placeholder="Reason for inventory variance..." class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t border-zinc-100">
        <button type="button" onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button type="submit" class="px-4 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs">Apply</button>
      </div>
    </form>
  `);
}

async function handleAdjustStock(e, prodId) {
  e.preventDefault();
  const tx_type = document.getElementById('adj-type').value;
  const qty = parseInt(document.getElementById('adj-qty').value);
  const notes = document.getElementById('adj-notes').value;

  try {
    await api('/inventory/adjust', 'POST', {
      product_id: prodId,
      quantity_change: qty,
      transaction_type: tx_type,
      notes
    });
    closeModal();
    showToast('success', 'Stock updated!');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function exportInventoryCSV() {
  window.open('/api/analytics/export/inventory-csv', '_blank');
}

// =========================================================================
// MODULE 4: SALES MANAGEMENT (POS)
// =========================================================================

let currentSaleCart = [];

async function renderSalesTab(container) {
  const [salesData, prodsData] = await Promise.all([
    api('/sales'),
    api('/products')
  ]);

  state.products = prodsData.products;
  const sales = salesData.sales;

  container.innerHTML = `
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div class="lg:col-span-5 bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col">
        <div class="border-b border-zinc-100 pb-3 mb-4 flex items-center justify-between">
          <h3 class="font-bold text-zinc-900 text-sm">Customer Bill (POS)</h3>
          <span class="text-[10px] text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded font-mono font-semibold">₹ INR</span>
        </div>

        <div class="mb-3">
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Customer Name</label>
          <input type="text" id="sale-customer" value="Walk-in Customer" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>

        <div class="space-y-3 mb-4 p-3 bg-zinc-50 rounded-xl border border-zinc-200">
          <div>
            <label class="block text-xs font-semibold text-zinc-600 mb-1">Choose Item</label>
            <select id="pos-prod-select" onchange="updatePosStockHint()"
              class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white font-medium">
              <option value="">-- Select Product --</option>
              ${state.products.map(p => `
                <option value="${p.id}" data-price="${p.selling_price}" data-stock="${p.current_stock}" data-name="${p.name}">
                  ${p.name} (₹${Number(p.selling_price).toFixed(2)}) — [${p.current_stock} in stock]
                </option>
              `).join('')}
            </select>
            <p id="pos-stock-hint" class="text-[10px] text-zinc-400 mt-1"></p>
          </div>

          <div class="flex gap-2">
            <div class="w-1/2">
              <label class="block text-xs font-semibold text-zinc-600 mb-1">Quantity</label>
              <input type="number" id="pos-qty" min="1" value="1" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
            </div>
            <div class="w-1/2 flex items-end">
              <button onclick="addItemToSaleCart()"
                class="w-full py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
                + Add To Bill
              </button>
            </div>
          </div>
        </div>

        <div class="flex-1 overflow-y-auto mb-4 border rounded-xl min-h-[140px] max-h-[220px]">
          <table class="w-full text-left text-xs">
            <thead class="bg-zinc-100 text-zinc-500 font-semibold border-b">
              <tr>
                <th class="p-2">Item</th>
                <th class="p-2 text-center">Qty</th>
                <th class="p-2 text-right">Price (₹)</th>
                <th class="p-2 text-right">Total (₹)</th>
                <th class="p-2 text-center">✕</th>
              </tr>
            </thead>
            <tbody id="pos-cart-tbody" class="divide-y divide-zinc-100">
              <tr><td colspan="5" class="p-4 text-center text-zinc-400">Bill is empty</td></tr>
            </tbody>
          </table>
        </div>

        <div class="border-t border-zinc-100 pt-3 space-y-3">
          <div class="flex items-center justify-between">
            <span class="text-xs font-semibold text-zinc-600">Total Bill Amount:</span>
            <span id="pos-cart-total" class="text-xl font-bold text-zinc-900">₹0.00</span>
          </div>
          <button onclick="submitSaleTransaction()" id="btn-complete-sale" disabled
            class="w-full py-2.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-bold rounded-xl shadow-sm text-xs transition-all">
            Checkout & Deduct Stock
          </button>
        </div>
      </div>

      <div class="lg:col-span-7 bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col">
        <div class="border-b border-zinc-100 pb-3 mb-4 flex items-center justify-between">
          <h3 class="font-bold text-zinc-900 text-sm">Recent Transactions (30 Days)</h3>
          <button onclick="exportSalesCSV()" class="text-xs text-zinc-900 hover:underline font-semibold font-semibold">
            Export Sales CSV
          </button>
        </div>
        <div class="flex-1 overflow-x-auto">
          <table class="w-full text-left text-xs">
            <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b">
              <tr>
                <th class="py-2.5 px-3">Invoice #</th>
                <th class="py-2.5 px-3">Date</th>
                <th class="py-2.5 px-3">Customer</th>
                <th class="py-2.5 px-3 text-right">Total (₹)</th>
                <th class="py-2.5 px-3 text-right">Receipt</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-zinc-100">
              ${sales.map(s => `
                <tr class="hover:bg-zinc-50">
                  <td class="py-2.5 px-3 font-mono font-medium text-zinc-900">${s.invoice_number}</td>
                  <td class="py-2.5 px-3 text-zinc-600">${s.sale_date}</td>
                  <td class="py-2.5 px-3 text-zinc-900 font-medium">${s.customer_name}</td>
                  <td class="py-2.5 px-3 text-right font-bold text-zinc-900">₹${Number(s.total_amount).toFixed(2)}</td>
                  <td class="py-2.5 px-3 text-right">
                    <button onclick="viewSaleReceipt(${s.id})" class="text-zinc-900 hover:underline font-semibold font-semibold">Receipt</button>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  currentSaleCart = [];
}

function updatePosStockHint() {
  const sel = document.getElementById('pos-prod-select');
  const hint = document.getElementById('pos-stock-hint');
  if (!sel || !hint) return;
  const opt = sel.options[sel.selectedIndex];
  if (!opt || !opt.value) {
    hint.textContent = '';
    return;
  }
  const stock = parseInt(opt.getAttribute('data-stock') || '0');
  hint.textContent = `Stock available: ${stock} units`;
  if (stock === 0) hint.className = 'text-[10px] text-rose-600 font-bold mt-1';
  else hint.className = 'text-[10px] text-zinc-500 mt-1';
}

function addItemToSaleCart() {
  const sel = document.getElementById('pos-prod-select');
  const qtyInput = document.getElementById('pos-qty');
  if (!sel || !sel.value) {
    showToast('warning', 'Please select an item');
    return;
  }
  const opt = sel.options[sel.selectedIndex];
  const prodId = parseInt(sel.value);
  const name = opt.getAttribute('data-name');
  const price = parseFloat(opt.getAttribute('data-price'));
  const stock = parseInt(opt.getAttribute('data-stock'));
  const qty = parseInt(qtyInput.value) || 1;

  if (qty <= 0) {
    showToast('error', 'Quantity must be at least 1');
    return;
  }

  const existing = currentSaleCart.find(i => i.product_id === prodId);
  const currentInCart = existing ? existing.quantity : 0;

  if (currentInCart + qty > stock) {
    showToast('error', `Only ${stock} units available (${currentInCart} in bill).`);
    return;
  }

  if (existing) {
    existing.quantity += qty;
  } else {
    currentSaleCart.push({ product_id: prodId, name, unit_price: price, quantity: qty });
  }

  renderPosCart();
}

function removePosCartItem(idx) {
  currentSaleCart.splice(idx, 1);
  renderPosCart();
}

function renderPosCart() {
  const tbody = document.getElementById('pos-cart-tbody');
  const totalEl = document.getElementById('pos-cart-total');
  const btn = document.getElementById('btn-complete-sale');
  if (!tbody || !totalEl) return;

  if (currentSaleCart.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="p-4 text-center text-zinc-400">Bill is empty</td></tr>`;
    totalEl.textContent = '₹0.00';
    if (btn) btn.disabled = true;
    return;
  }

  let total = 0;
  tbody.innerHTML = currentSaleCart.map((it, idx) => {
    const sub = it.quantity * it.unit_price;
    total += sub;
    return `
      <tr>
        <td class="p-2 font-medium text-zinc-900">${it.name}</td>
        <td class="p-2 text-center font-bold text-zinc-600">${it.quantity}</td>
        <td class="p-2 text-right text-zinc-600">₹${it.unit_price.toFixed(2)}</td>
        <td class="p-2 text-right font-bold text-zinc-900">₹${sub.toFixed(2)}</td>
        <td class="p-2 text-center">
          <button onclick="removePosCartItem(${idx})" class="text-zinc-400 hover:text-rose-600 font-bold">✕</button>
        </td>
      </tr>
    `;
  }).join('');

  totalEl.textContent = `₹${total.toFixed(2)}`;
  if (btn) btn.disabled = false;
}

async function submitSaleTransaction() {
  if (currentSaleCart.length === 0) return;
  const customer = document.getElementById('sale-customer')?.value || 'Walk-in Customer';

  try {
    const res = await api('/sales', 'POST', {
      customer_name: customer,
      items: currentSaleCart
    });

    showToast('success', `Bill ${res.invoice_number} completed (₹${res.total_amount})!`);
    currentSaleCart = [];
    viewSaleReceipt(res.sale_id);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function viewSaleReceipt(saleId) {
  const data = await api(`/sales/${saleId}`);
  const s = data.sale;

  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <div>
        <h3 class="font-bold text-base text-zinc-900">Sales Invoice</h3>
        <p class="text-[11px] font-mono text-zinc-900">${s.invoice_number}</p>
      </div>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <div class="p-5 space-y-3.5">
      <div class="flex justify-between text-xs text-zinc-600 border-b pb-3">
        <div>
          <p><span class="font-semibold text-zinc-600">Date:</span> ${s.sale_date}</p>
          <p class="mt-0.5"><span class="font-semibold text-zinc-600">Customer:</span> ${s.customer_name}</p>
        </div>
        <div class="text-right">
          <p><span class="font-semibold text-zinc-600">Cashier:</span> ${s.cashier_name || 'Staff'}</p>
          <p class="mt-0.5 text-emerald-600 font-semibold">Paid in Cash/UPI</p>
        </div>
      </div>

      <table class="w-full text-xs text-left">
        <thead class="bg-zinc-50 text-zinc-500 font-semibold border-b">
          <tr>
            <th class="p-2">Item</th>
            <th class="p-2 text-center">Qty</th>
            <th class="p-2 text-right">Rate (₹)</th>
            <th class="p-2 text-right">Total (₹)</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-zinc-100">
          ${s.items.map(it => `
            <tr>
              <td class="p-2">
                <p class="font-semibold text-zinc-900">${it.product_name}</p>
                <p class="text-[9px] font-mono text-zinc-400">${it.sku}</p>
              </td>
              <td class="p-2 text-center font-bold text-zinc-600">${it.quantity}</td>
              <td class="p-2 text-right text-zinc-600">₹${Number(it.unit_price).toFixed(2)}</td>
              <td class="p-2 text-right font-bold text-zinc-900">₹${Number(it.subtotal).toFixed(2)}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>

      <div class="border-t pt-3 flex justify-between items-center">
        <span class="text-xs font-bold text-zinc-600">Grand Total:</span>
        <span class="text-lg font-bold text-emerald-600">₹${Number(s.total_amount).toFixed(2)}</span>
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t">
        <button onclick="window.print()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs font-semibold">Print</button>
        <button onclick="closeModal()" class="px-4 py-1.5 bg-zinc-900 text-white rounded-xl text-xs font-semibold">Done</button>
      </div>
    </div>
  `);
}

async function exportSalesCSV() {
  window.open('/api/analytics/export/sales-csv', '_blank');
}

// =========================================================================
// MODULE 5: PURCHASES (WHOLESALE ORDERS)
// =========================================================================

async function renderPurchasesTab(container) {
  const [purData, supsData, prodsData] = await Promise.all([
    api('/purchases'),
    api('/suppliers'),
    api('/products')
  ]);

  state.suppliers = supsData.suppliers;
  state.products = prodsData.products;
  const purchases = purData.purchases;

  container.innerHTML = `
    <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm mb-6 flex items-center justify-between">
      <div>
        <h3 class="font-bold text-zinc-900 text-sm">Wholesale Procurement (Orders)</h3>
        <p class="text-xs text-zinc-500">Order inventory from distributors and receive stock into the store</p>
      </div>

      ${state.user.role === 'admin' ? `
        <button onclick="openCreatePurchaseModal()"
          class="px-3.5 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-sm flex items-center gap-1.5 transition-colors">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/></svg>
          <span>Create Order</span>
        </button>
      ` : ''}
    </div>

    <div class="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b">
            <tr>
              <th class="py-3 px-4">PO Number</th>
              <th class="py-3 px-4">Distributor</th>
              <th class="py-3 px-4">Order Date</th>
              <th class="py-3 px-4">Expected Delivery</th>
              <th class="py-3 px-4 text-right">Items</th>
              <th class="py-3 px-4 text-right">Total Cost (₹)</th>
              <th class="py-3 px-4 text-center">Status</th>
              <th class="py-3 px-4 text-right">Actions</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-100">
            ${purchases.length === 0 ? `
              <tr><td colspan="8" class="text-center py-8 text-zinc-400">No purchase orders found.</td></tr>
            ` : purchases.map(po => `
              <tr class="hover:bg-zinc-50">
                <td class="py-3 px-4 font-mono font-semibold text-zinc-900 text-[11px]">${po.po_number}</td>
                <td class="py-3 px-4 font-semibold text-zinc-900">${po.supplier_name}</td>
                <td class="py-3 px-4 text-zinc-600">${po.order_date}</td>
                <td class="py-3 px-4 text-zinc-600">${po.expected_delivery_date || '-'}</td>
                <td class="py-3 px-4 text-right text-zinc-600">${po.item_count || 1}</td>
                <td class="py-3 px-4 text-right font-bold text-zinc-900">₹${Number(po.total_cost).toFixed(2)}</td>
                <td class="py-3 px-4 text-center">
                  <span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                    po.status === 'completed' ? 'badge-success' : (po.status === 'cancelled' ? 'badge-critical' : 'badge-warning')
                  }">
                    ${po.status.toUpperCase()}
                  </span>
                </td>
                <td class="py-3 px-4 text-right space-x-1">
                  ${po.status === 'pending' ? `
                    <button onclick="confirmReceivePurchase(${po.id}, '${po.po_number}')"
                      class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white font-semibold rounded-lg text-[10px]">
                      Receive Stock ✓
                    </button>
                    ${state.user.role === 'admin' ? `
                      <button onclick="cancelPurchaseOrder(${po.id})"
                        class="px-2 py-1 border border-rose-300 text-rose-600 hover:bg-rose-50 rounded-lg text-[10px]">
                        Cancel
                      </button>
                    ` : ''}
                  ` : `
                    <span class="text-[11px] text-zinc-400">Received</span>
                  `}
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function openCreatePurchaseModal() {
  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <h3 class="font-bold text-base text-zinc-900">Create Wholesale Order</h3>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <form onsubmit="handleCreatePurchase(event)" class="p-5 space-y-3">
      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Select Distributor *</label>
        <select id="po-supplier" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white">
          ${state.suppliers.map(s => `<option value="${s.id}">${s.name} (${s.lead_time_days} days lead)</option>`).join('')}
        </select>
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Item *</label>
        <select id="po-product" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white">
          ${state.products.map(p => `<option value="${p.id}" data-cost="${p.purchase_cost}">${p.name} (Wholesale Cost: ₹${Number(p.purchase_cost).toFixed(2)})</option>`).join('')}
        </select>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Order Quantity *</label>
          <input type="number" id="po-qty" min="1" value="30" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Unit Rate (₹)</label>
          <input type="number" step="0.50" id="po-cost" placeholder="From catalog" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
        </div>
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Delivery Notes</label>
        <input type="text" id="po-notes" placeholder="Delivery instructions..." class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t">
        <button type="button" onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button type="submit" class="px-4 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs">Submit Order</button>
      </div>
    </form>
  `);
}

async function handleCreatePurchase(e) {
  e.preventDefault();
  const supId = parseInt(document.getElementById('po-supplier').value);
  const prodId = parseInt(document.getElementById('po-product').value);
  const qty = parseInt(document.getElementById('po-qty').value);
  const prod = state.products.find(p => p.id === prodId);
  const cost = parseFloat(document.getElementById('po-cost').value) || (prod ? prod.purchase_cost : 50.0);
  const notes = document.getElementById('po-notes').value;

  try {
    await api('/purchases', 'POST', {
      supplier_id: supId,
      items: [{ product_id: prodId, quantity: qty, unit_cost: cost }],
      notes
    });
    closeModal();
    showToast('success', 'Purchase order created!');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function confirmReceivePurchase(purId, poNum) {
  try {
    await api(`/purchases/${purId}/receive`, 'POST');
    showToast('success', `Stock received for ${poNum}!`);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function cancelPurchaseOrder(purId) {
  try {
    await api(`/purchases/${purId}/cancel`, 'POST');
    showToast('info', 'Order cancelled');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// MODULE 6: SUPPLIER (VENDOR) MANAGEMENT — ADD & EDIT
// =========================================================================

async function renderSuppliersTab(container) {
  const supsData = await api('/suppliers');
  state.suppliers = supsData.suppliers;

  container.innerHTML = `
    <!-- Top Action Bar -->
    <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm mb-6 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div>
        <h3 class="font-bold text-zinc-900 text-base tracking-tight">Suppliers & Vendor Directory</h3>
        <p class="text-xs text-zinc-500 mt-0.5">Manage delivery lead times, contact details, and add or edit supplier profiles</p>
      </div>

      ${state.user.role === 'admin' ? `
        <button onclick="openAddSupplierModal()"
          class="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-sm transition-all flex items-center gap-1.5 self-start sm:self-auto">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/></svg>
          <span>+ Add New Supplier</span>
        </button>
      ` : ''}
    </div>

    <!-- Suppliers Grid Cards -->
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
      ${state.suppliers.map(s => `
        <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm hover:border-zinc-300 transition-all flex flex-col justify-between">
          <div>
            <div class="flex items-start justify-between mb-3">
              <h4 class="font-bold text-zinc-900 text-sm leading-tight">${s.name}</h4>
              <span class="text-[10px] px-2 py-0.5 rounded-full font-bold bg-zinc-50 text-zinc-800 border border-zinc-200">
                ${s.lead_time_days}d Lead
              </span>
            </div>

            <div class="text-xs text-zinc-600 space-y-1.5 mb-4">
              <p class="flex items-center gap-2">
                <span class="text-zinc-400 w-16 text-[11px]">Contact:</span>
                <span class="font-medium text-zinc-900">${s.contact_name || '-'}</span>
              </p>
              <p class="flex items-center gap-2">
                <span class="text-zinc-400 w-16 text-[11px]">Phone:</span>
                <span class="font-mono text-zinc-900">${s.phone || '-'}</span>
              </p>
              <p class="flex items-center gap-2">
                <span class="text-zinc-400 w-16 text-[11px]">Email:</span>
                <span class="text-zinc-600 truncate">${s.email || '-'}</span>
              </p>
              <p class="flex items-start gap-2">
                <span class="text-zinc-400 w-16 text-[11px] flex-shrink-0">Address:</span>
                <span class="text-zinc-600 text-[11px] leading-tight">${s.address || '-'}</span>
              </p>
            </div>
          </div>

          ${state.user.role === 'admin' ? `
            <div class="pt-3 border-t border-zinc-100 flex items-center justify-between text-xs">
              <button onclick="openEditSupplierModal(${s.id})"
                class="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-50 hover:text-zinc-800 text-zinc-600 font-semibold rounded-lg transition-colors flex items-center gap-1">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"/></svg>
                <span>Edit Vendor</span>
              </button>
              <button onclick="deleteSupplierConfirm(${s.id}, '${s.name}')"
                class="p-1.5 text-zinc-400 hover:text-rose-600 hover:bg-rose-50 rounded-lg transition-colors" title="Delete Supplier">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"/></svg>
              </button>
            </div>
          ` : ''}
        </div>
      `).join('')}
    </div>
  `;
}

function openAddSupplierModal() {
  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <h3 class="font-bold text-base text-zinc-900">Add New Supplier (Vendor)</h3>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <form onsubmit="handleCreateSupplier(event)" class="p-5 space-y-3.5">
      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Company / Agency Name *</label>
        <input type="text" id="sup-name" required placeholder="e.g. Parle Biscuit Distributors" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Contact Person</label>
          <input type="text" id="sup-contact" placeholder="Manager Name" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Delivery Lead Time (Days) *</label>
          <input type="number" id="sup-lead" min="1" value="2" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Phone Number</label>
          <input type="text" id="sup-phone" placeholder="+91-98XXX-XXXXX" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Email Address</label>
          <input type="email" id="sup-email" placeholder="orders@supplier.in" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Depot / Warehouse Address</label>
        <input type="text" id="sup-addr" placeholder="Market Yard, Sector 18..." class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t">
        <button type="button" onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button type="submit" class="px-4 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs">Save Supplier</button>
      </div>
    </form>
  `);
}

async function handleCreateSupplier(e) {
  e.preventDefault();
  const body = {
    name: document.getElementById('sup-name').value.trim(),
    contact_name: document.getElementById('sup-contact').value.trim(),
    lead_time_days: parseInt(document.getElementById('sup-lead').value) || 2,
    phone: document.getElementById('sup-phone').value.trim(),
    email: document.getElementById('sup-email').value.trim(),
    address: document.getElementById('sup-addr').value.trim()
  };

  try {
    await api('/suppliers', 'POST', body);
    closeModal();
    showToast('success', `Supplier '${body.name}' added successfully!`);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

function openEditSupplierModal(supId) {
  const sup = state.suppliers.find(s => s.id === supId);
  if (!sup) return;

  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <div>
        <h3 class="font-bold text-base text-zinc-900">Edit Supplier Information</h3>
        <p class="text-xs text-zinc-500">Update contact, delivery lead time, or address</p>
      </div>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <form onsubmit="handleUpdateSupplier(event, ${sup.id})" class="p-5 space-y-3.5">
      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Company / Agency Name *</label>
        <input type="text" id="edit-sup-name" value="${sup.name}" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Contact Person</label>
          <input type="text" id="edit-sup-contact" value="${sup.contact_name || ''}" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Delivery Lead Time (Days) *</label>
          <input type="number" id="edit-sup-lead" min="1" value="${sup.lead_time_days || 2}" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
        </div>
      </div>

      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Phone Number</label>
          <input type="text" id="edit-sup-phone" value="${sup.phone || ''}" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
        <div>
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Email Address</label>
          <input type="email" id="edit-sup-email" value="${sup.email || ''}" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
        </div>
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Warehouse / Depot Address</label>
        <input type="text" id="edit-sup-addr" value="${sup.address || ''}" class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t">
        <button type="button" onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button type="submit" class="px-4 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs shadow-sm">Save Changes</button>
      </div>
    </form>
  `);
}

async function handleUpdateSupplier(e, supId) {
  e.preventDefault();
  const body = {
    name: document.getElementById('edit-sup-name').value.trim(),
    contact_name: document.getElementById('edit-sup-contact').value.trim(),
    lead_time_days: parseInt(document.getElementById('edit-sup-lead').value) || 2,
    phone: document.getElementById('edit-sup-phone').value.trim(),
    email: document.getElementById('edit-sup-email').value.trim(),
    address: document.getElementById('edit-sup-addr').value.trim()
  };

  try {
    await api(`/suppliers/${supId}`, 'PUT', body);
    closeModal();
    showToast('success', `Supplier '${body.name}' updated successfully!`);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

function deleteSupplierConfirm(supId, supName) {
  openModal(`
    <div class="p-6 text-center">
      <h3 class="font-bold text-base text-zinc-900 mb-1">Delete Supplier</h3>
      <p class="text-xs text-zinc-600 mb-5">Remove vendor <span class="font-bold">${supName}</span> from the directory?</p>
      <div class="flex justify-center gap-2">
        <button onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button onclick="executeDeleteSupplier(${supId})" class="px-4 py-1.5 bg-rose-600 hover:bg-rose-700 text-white font-semibold rounded-xl text-xs">Delete</button>
      </div>
    </div>
  `);
}

async function executeDeleteSupplier(supId) {
  try {
    await api(`/suppliers/${supId}`, 'DELETE');
    closeModal();
    showToast('info', 'Supplier deleted');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// MODULE 7: MACHINE LEARNING DEMAND FORECASTING
// =========================================================================

let selectedForecastProductId = null;
let selectedHorizon = 7;

async function renderForecastingTab(container) {
  const [data, threshData] = await Promise.all([
    api('/forecasting/products'),
    api('/forecasting/ai-thresholds')
  ]);
  const products = data.products;
  state.aiThresholds = threshData.thresholds || [];

  if (!selectedForecastProductId && products.length > 0) {
    selectedForecastProductId = products[0].id;
  }

  container.innerHTML = `
    <div class="bg-white text-zinc-900 p-6 rounded-2xl shadow-xs border border-zinc-200 mb-6">
      <div class="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div class="flex items-center gap-2 mb-1.5">
            <span class="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-zinc-100 text-zinc-800 border border-zinc-200">
              Supervised Machine Learning
            </span>
            <span class="text-xs text-zinc-500">Ridge Regression Time-Series</span>
          </div>
          <h2 class="text-lg font-bold tracking-tight text-zinc-900">Demand Forecasting & Autonomous Threshold Engine</h2>
          <p class="text-xs text-zinc-600 mt-1 max-w-2xl leading-relaxed">
            Trained on 60 days of historical daily retail sales (lag 1, lag 7, rolling 7d & 30d means, day of week, weekend indicator, pricing in ₹). Automatically derives demand volatility (σ) to predict optimal safety buffers and min reorder thresholds without manual guesswork.
          </p>
        </div>

        ${state.user.role === 'admin' ? `
          <button onclick="trainAllModelsConfirm()"
            class="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-xs transition-all flex items-center gap-1.5 whitespace-nowrap">
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
            <span>Retrain All Models</span>
          </button>
        ` : ''}
      </div>
    </div>

    <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm mb-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
      <div class="flex items-center gap-3 flex-1">
        <label class="text-xs font-bold uppercase tracking-wider text-zinc-500">Select Item:</label>
        <select id="forecast-prod-picker" onchange="changeForecastProduct(this.value)"
          class="text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-white font-semibold text-zinc-900 focus:outline-none focus:ring-2 focus:ring-zinc-900">
          ${products.map(p => `
            <option value="${p.id}" ${p.id === selectedForecastProductId ? 'selected' : ''}>
              ${p.name} (${p.sku})
            </option>
          `).join('')}
        </select>
      </div>

      <div class="flex items-center gap-2">
        <span class="text-xs font-semibold text-zinc-500">Horizon:</span>
        <div class="bg-zinc-100 p-1 rounded-xl flex gap-1 text-xs font-semibold">
          <button onclick="changeForecastHorizon(7)" class="px-3 py-1 rounded-lg transition-colors ${selectedHorizon === 7 ? 'bg-white shadow-sm text-zinc-900 font-bold' : 'text-zinc-600 hover:text-zinc-900'}">Next 7 Days</button>
          <button onclick="changeForecastHorizon(14)" class="px-3 py-1 rounded-lg transition-colors ${selectedHorizon === 14 ? 'bg-white shadow-sm text-zinc-900 font-bold' : 'text-zinc-600 hover:text-zinc-900'}">Next 14 Days</button>
          <button onclick="changeForecastHorizon(30)" class="px-3 py-1 rounded-lg transition-colors ${selectedHorizon === 30 ? 'bg-white shadow-sm text-zinc-900 font-bold' : 'text-zinc-600 hover:text-zinc-900'}">Next 30 Days</button>
        </div>
      </div>
    </div>

    <div id="forecast-detail-container">
      <div class="text-center py-12"><p class="text-zinc-400 text-xs">Loading forecast metrics...</p></div>
    </div>
  `;

  loadProductForecastDetail();
}

function changeForecastProduct(prodId) {
  selectedForecastProductId = parseInt(prodId);
  loadProductForecastDetail();
}

function changeForecastHorizon(days) {
  selectedHorizon = days;
  loadProductForecastDetail();
}

async function loadProductForecastDetail() {
  const container = document.getElementById('forecast-detail-container');
  if (!container || !selectedForecastProductId) return;

  const data = await api(`/forecasting/predict/${selectedForecastProductId}?horizon=${selectedHorizon}`);

  if (!data.success) {
    container.innerHTML = `
      <div class="p-5 bg-amber-50 border border-amber-200 rounded-2xl text-amber-800 text-xs">
        <h4 class="font-bold text-sm mb-1">Notice</h4>
        <p>${data.message}</p>
      </div>
    `;
    return;
  }

  const ev = data.evaluation;

  container.innerHTML = `
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between">
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">ML Test MAE</p>
          <span class="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-600 border border-emerald-200">Ridge</span>
        </div>
        <h3 class="text-2xl font-bold text-zinc-900 mt-1">${ev.mae !== 'N/A' ? Number(ev.mae).toFixed(2) : 'N/A'} <span class="text-xs font-normal text-zinc-400">units</span></h3>
        <p class="text-xs text-zinc-400 mt-0.5">Mean Absolute Error</p>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between">
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">Baseline MAE</p>
          <span class="text-[10px] font-bold px-1.5 py-0.5 rounded bg-zinc-100 text-zinc-600 border">7-Day MA</span>
        </div>
        <h3 class="text-2xl font-bold text-zinc-600 mt-1">${ev.baseline_mae !== 'N/A' ? Number(ev.baseline_mae).toFixed(2) : 'N/A'} <span class="text-xs font-normal text-zinc-400">units</span></h3>
        <p class="text-xs text-zinc-400 mt-0.5">Moving average benchmark</p>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between">
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">ML Test RMSE</p>
          <span class="text-[10px] font-bold px-1.5 py-0.5 rounded bg-zinc-50 text-zinc-900 border border-zinc-200">Root Mean Sq</span>
        </div>
        <h3 class="text-2xl font-bold text-zinc-900 mt-1">${ev.rmse !== 'N/A' ? Number(ev.rmse).toFixed(2) : 'N/A'}</h3>
        <p class="text-xs text-zinc-400 mt-0.5">Outlier penalty metric</p>
      </div>

      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
        <div class="flex items-center justify-between">
          <p class="text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">${selectedHorizon}-Day Total Demand</p>
          <span class="text-[10px] font-bold px-1.5 py-0.5 rounded bg-purple-50 text-purple-600 border border-purple-200">Forecast</span>
        </div>
        <h3 class="text-2xl font-bold text-purple-600 mt-1">${data.total_forecasted_demand} <span class="text-xs font-normal text-zinc-400">units</span></h3>
        <p class="text-xs text-zinc-400 mt-0.5">Avg ~${data.daily_average_demand} units / day</p>
      </div>
    </div>

    <!-- Chart -->
    <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm mb-6">
      <div class="flex items-center justify-between mb-4">
        <div>
          <h3 class="text-sm font-bold text-zinc-900">Historical Sales vs Predicted Demand (Next ${selectedHorizon} Days)</h3>
          <p class="text-xs text-zinc-400">Continuous daily customer demand projection</p>
        </div>
        <div class="flex items-center gap-3 text-xs font-semibold">
          <span class="flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-full bg-zinc-400"></span> Actual Sales</span>
          <span class="flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-full bg-zinc-900"></span> ML Predicted Demand</span>
        </div>
      </div>
      <div class="h-64">
        <canvas id="chart-forecast-comparison"></canvas>
      </div>
    </div>

    <!-- Autonomous AI Thresholds Analysis Table -->
    <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
      <div class="mb-4">
        <div class="flex items-center gap-2 mb-1">
          <span class="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse"></span>
          <h3 class="text-sm font-bold text-zinc-900">Autonomous Inventory Threshold & Safety Buffer Derivation</h3>
          <span class="text-[10px] font-mono px-2 py-0.5 rounded font-bold bg-zinc-50 text-zinc-800 border border-zinc-200">60-Day Sales Variance Model</span>
        </div>
        <p class="text-xs text-zinc-500 leading-relaxed max-w-4xl">
          <strong>Why manual thresholds are obsolete:</strong> Instead of asking store managers to manually guess safety buffers and reorder points, Quickstock analyzes 60 days of historical sales demand variance (σ<sub>D</sub>), vendor delivery lead times (L), and 95% cycle-service level criteria (Z = 1.65) to automatically calculate both the <strong>Safety Buffer</strong> (<code>SS = ⌈1.65 × σ<sub>D</sub> × √L⌉</code>) and the <strong>Minimum Reorder Point</strong> (<code>ROP = ⌈Lead Time Forecast + SS⌉</code>).
        </p>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b border-zinc-200">
            <tr>
              <th class="py-3 px-3">Item / SKU</th>
              <th class="py-3 px-3 text-right">60d Volatility (σ<sub>D</sub>)</th>
              <th class="py-3 px-3 text-center">Lead Time (L)</th>
              <th class="py-3 px-3 text-right">ML Lead Forecast</th>
              <th class="py-3 px-3 text-right font-semibold text-emerald-700">AI Safety Buffer (SS)</th>
              <th class="py-3 px-3 text-right font-bold text-zinc-800">AI Min Threshold (ROP)</th>
              <th class="py-3 px-3 text-right">Current Stock</th>
              <th class="py-3 px-3 text-center">Reorder Status</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-100">
            ${(state.aiThresholds || []).map(t => {
              const isUrgent = t.current_stock === 0;
              const isLow = t.current_stock > 0 && t.current_stock <= t.ai_min_stock;
              const badge = isUrgent ? 'badge-critical' : (isLow ? 'badge-warning' : 'badge-success');
              const statusText = isUrgent ? 'Out of Stock' : (isLow ? 'Reorder Needed' : 'Adequate');
              return `
                <tr class="hover:bg-zinc-50 ${t.id === selectedForecastProductId ? 'bg-zinc-50/50' : ''}">
                  <td class="py-2.5 px-3">
                    <p class="font-bold text-zinc-900">${t.name}</p>
                    <p class="font-mono text-zinc-900 text-[10px]">${t.sku}</p>
                  </td>
                  <td class="py-2.5 px-3 text-right font-mono text-zinc-600">${t.ai_demand_sigma ? Number(t.ai_demand_sigma).toFixed(2) : '3.80'}</td>
                  <td class="py-2.5 px-3 text-center text-zinc-600 font-semibold">${t.lead_time_days}d</td>
                  <td class="py-2.5 px-3 text-right font-semibold text-zinc-900">~${t.ai_lead_time_demand ? Math.round(t.ai_lead_time_demand) : 25}</td>
                  <td class="py-2.5 px-3 text-right font-bold text-emerald-700 bg-emerald-50/40">
                    ${t.ai_safety_stock} <span class="text-[9px] font-mono text-emerald-600">units</span>
                  </td>
                  <td class="py-2.5 px-3 text-right font-bold text-zinc-800 bg-zinc-50/50">
                    ${t.ai_min_stock} <span class="text-[9px] font-mono text-zinc-900">units</span>
                  </td>
                  <td class="py-2.5 px-3 text-right font-bold ${isUrgent ? 'text-rose-600' : (isLow ? 'text-amber-600' : 'text-zinc-900')}">
                    ${t.current_stock}
                  </td>
                  <td class="py-2.5 px-3 text-center">
                    <span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${badge}">${statusText}</span>
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;

  if (window.Chart) {
    const ctx = document.getElementById('chart-forecast-comparison')?.getContext('2d');
    if (ctx) {
      const histLabels = data.recent_history.map(h => h.date.slice(5));
      const histValues = data.recent_history.map(h => h.quantity);
      const foreLabels = data.forecast_points.map(f => f.date.slice(5));
      const foreValues = data.forecast_points.map(f => f.predicted_quantity);
      const allLabels = [...histLabels, ...foreLabels];

      const histDatasetData = [...histValues, ...new Array(foreValues.length).fill(null)];
      const foreDatasetData = [
        ...new Array(histValues.length - 1).fill(null),
        histValues[histValues.length - 1],
        ...foreValues
      ];

      state.chartInstances.forecast = new Chart(ctx, {
        type: 'line',
        data: {
          labels: allLabels,
          datasets: [
            {
              label: 'Actual Sales',
              data: histDatasetData,
              borderColor: '#64748b',
              backgroundColor: 'rgba(100, 116, 139, 0.08)',
              borderWidth: 2,
              tension: 0.2,
              fill: true,
              pointRadius: 2.5
            },
            {
              label: 'ML Predicted Demand',
              data: foreDatasetData,
              borderColor: '#18181B',
              backgroundColor: 'rgba(24, 24, 27, 0.08)',
              borderWidth: 2.5,
              borderDash: [5, 5],
              tension: 0.2,
              fill: true,
              pointRadius: 3.5,
              pointBackgroundColor: '#18181B'
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: { grid: { display: false } },
            y: { grid: { color: '#F4F4F5' }, title: { display: true, text: 'Quantity' } }
          }
        }
      });
    }
  }
}

async function trainAllModelsConfirm() {
  openModal(`
    <div class="p-6 text-center">
      <h3 class="font-bold text-base text-zinc-900 mb-1">Retrain All Models</h3>
      <p class="text-xs text-zinc-600 mb-5">Recalculates ML weights and evaluation metrics for all products.</p>
      <div class="flex justify-center gap-2">
        <button onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button onclick="executeTrainAllModels()" class="px-4 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs">Retrain Now</button>
      </div>
    </div>
  `);
}

async function executeTrainAllModels() {
  closeModal();
  showToast('info', 'Training ML models...');
  try {
    const res = await api('/forecasting/train-all', 'POST');
    showToast('success', `Retrained ML models for ${res.trained_count} products!`);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// MODULE 8: REPLENISHMENT PLANNING
// =========================================================================

async function renderRecommendationsTab(container) {
  const data = await api('/recommendations');
  const recs = data.recommendations;

  container.innerHTML = `
    <div class="bg-zinc-50 border border-zinc-200 rounded-2xl p-4 mb-6 text-zinc-600">
      <div class="flex items-start justify-between">
        <div class="space-y-0.5">
          <div class="flex items-center gap-2">
            <span class="px-2 py-0.5 rounded font-mono text-[10px] font-bold bg-zinc-900 text-white uppercase">Formula</span>
            <h3 class="font-bold text-zinc-900 text-xs">Replenishment Planning Engine</h3>
          </div>
          <p class="text-xs text-zinc-600">
            Target Stock = Expected Demand During Delivery Time + AI Dynamic Safety Buffer (1.65 × σ<sub>D</sub> × √L)
          </p>
          <p class="text-xs text-zinc-600">
            Suggested Reorder = <span class="font-mono font-bold text-zinc-800">max(0, Target Stock - Current Stock - Pending Orders)</span>
          </p>
        </div>

        <button onclick="recalculateRecommendations()"
          class="px-3 py-1.5 bg-white border border-zinc-300 hover:bg-zinc-50 text-zinc-800 font-semibold text-xs rounded-xl shadow-sm transition-colors flex items-center gap-1">
          Recalculate
        </button>
      </div>
    </div>

    <div class="bg-white rounded-2xl border border-zinc-200 shadow-sm overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b">
            <tr>
              <th class="py-3 px-4">Item / SKU</th>
              <th class="py-3 px-4">Distributor</th>
              <th class="py-3 px-4 text-center">Lead Time</th>
              <th class="py-3 px-4 text-right">Shop Stock</th>
              <th class="py-3 px-4 text-right">Forecasted Demand</th>
              <th class="py-3 px-4 text-right">AI Safety Buffer</th>
              <th class="py-3 px-4 text-right">Suggested Order</th>
              <th class="py-3 px-4 text-center">Status</th>
              <th class="py-3 px-4 text-right">Actions</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-100">
            ${recs.map(r => {
              let statusBadge = 'badge-success';
              let label = 'Stock Adequate';
              if (r.current_stock === 0) {
                statusBadge = 'badge-critical';
                label = 'Stockout Urgent';
              } else if (r.recommended_quantity > 0) {
                statusBadge = 'badge-warning';
                label = 'Reorder Needed';
              }

              return `
                <tr class="hover:bg-zinc-50">
                  <td class="py-3 px-4">
                    <p class="font-bold text-zinc-900 text-xs">${r.product_name}</p>
                    <p class="font-mono text-zinc-900 text-[10px]">${r.sku}</p>
                  </td>
                  <td class="py-3 px-4 text-zinc-600">${r.supplier_name || 'Wholesaler'}</td>
                  <td class="py-3 px-4 text-center font-semibold text-zinc-600">${r.lead_time_days}d</td>
                  <td class="py-3 px-4 text-right font-bold text-xs ${r.current_stock === 0 ? 'text-rose-600' : (r.current_stock <= 15 ? 'text-amber-600' : 'text-zinc-900')}">
                    ${r.current_stock}
                  </td>
                  <td class="py-3 px-4 text-right font-semibold text-zinc-900">${r.forecasted_demand}</td>
                  <td class="py-3 px-4 text-right font-bold text-emerald-700">
                    ${r.safety_stock} <span class="text-[9px] font-mono px-1 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200">AI</span>
                  </td>
                  <td class="py-3 px-4 text-right font-bold text-sm ${r.recommended_quantity > 0 ? 'text-zinc-800' : 'text-zinc-400'}">
                    ${r.recommended_quantity}
                  </td>
                  <td class="py-3 px-4 text-center">
                    <span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${statusBadge}">
                      ${label}
                    </span>
                  </td>
                  <td class="py-3 px-4 text-right">
                    ${r.recommended_quantity > 0 && state.user.role === 'admin' ? `
                      <button onclick="openApproveRecModal(${r.id}, '${r.product_name}', ${r.recommended_quantity}, ${r.purchase_cost || 50})"
                        class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white font-bold rounded-lg text-[10px]">
                        Order Now
                      </button>
                    ` : `
                      <span class="text-zinc-400 text-[11px]">Adequate</span>
                    `}
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

async function recalculateRecommendations() {
  showToast('info', 'Recalculating recommendations...');
  try {
    await api('/recommendations/recalculate', 'POST');
    showToast('success', 'Replenishment quantities updated!');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

function openApproveRecModal(recId, prodName, recQty, unitCost) {
  openModal(`
    <div class="p-5 border-b border-zinc-100 flex items-center justify-between">
      <div>
        <h3 class="font-bold text-base text-zinc-900">Approve Purchase Order</h3>
        <p class="text-xs text-zinc-500">${prodName}</p>
      </div>
      <button onclick="closeModal()" class="text-zinc-400 hover:text-zinc-600">✕</button>
    </div>
    <form onsubmit="handleApproveRec(event, ${recId})" class="p-5 space-y-3">
      <div class="bg-zinc-50 p-3 rounded-xl border border-zinc-100 text-xs">
        <p class="text-zinc-600">Suggested: <span class="font-bold text-zinc-900">${recQty} units</span></p>
        <p class="text-zinc-600 mt-0.5">Rate: <span class="font-bold text-zinc-900">₹${Number(unitCost).toFixed(2)}</span></p>
      </div>

      <div>
        <label class="block text-xs font-semibold text-zinc-600 mb-1">Approved Quantity *</label>
        <input type="number" id="appr-qty" min="1" value="${recQty}" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-bold">
      </div>

      <div class="pt-3 flex justify-end gap-2 border-t">
        <button type="button" onclick="closeModal()" class="px-3.5 py-1.5 border rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Cancel</button>
        <button type="submit" class="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-semibold rounded-xl text-xs">Generate PO</button>
      </div>
    </form>
  `);
}

async function handleApproveRec(e, recId) {
  e.preventDefault();
  const qty = parseInt(document.getElementById('appr-qty').value);

  try {
    const res = await api(`/recommendations/${recId}/approve`, 'POST', { approved_quantity: qty });
    closeModal();
    showToast('success', `Created Purchase Order ${res.po_number} for ${res.ordered_quantity} units!`);
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// MODULE 9: ALERTS
// =========================================================================

async function renderAlertsTab(container) {
  const notifsData = await api('/notifications');
  const list = notifsData.notifications;

  container.innerHTML = `
    <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm mb-6 flex items-center justify-between">
      <div>
        <h3 class="font-bold text-zinc-900 text-sm">Stock Alerts</h3>
        <p class="text-xs text-zinc-500">Low stock, stockout, and demand surge alerts</p>
      </div>
      <div class="flex gap-2">
        <button onclick="triggerAlertsScan()" class="px-3 py-1.5 border rounded-xl text-xs font-semibold hover:bg-zinc-50 text-zinc-600">
          Re-scan
        </button>
        <button onclick="markAllAlertsRead()" class="px-3.5 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-sm">
          Mark All Read
        </button>
      </div>
    </div>

    <div class="space-y-2.5">
      ${list.length === 0 ? `
        <div class="bg-white p-12 text-center rounded-2xl border border-zinc-200 text-zinc-400">
          <p class="font-bold text-zinc-600 text-sm">No Unresolved Alerts</p>
          <p class="text-xs text-zinc-400 mt-0.5">All item stock levels are healthy.</p>
        </div>
      ` : list.map(a => {
        const isCrit = a.severity === 'critical';
        return `
          <div class="p-3.5 rounded-2xl border transition-all ${
            a.is_read ? 'bg-white border-zinc-200 opacity-60' : (isCrit ? 'bg-rose-50/70 border-rose-200' : 'bg-amber-50/70 border-amber-200')
          } flex items-start justify-between gap-3">
            <div class="flex items-start gap-2.5">
              <div class="mt-0.5 w-7 h-7 rounded-lg flex items-center justify-center ${
                isCrit ? 'bg-rose-200 text-rose-700' : 'bg-amber-200 text-amber-700'
              }">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"/></svg>
              </div>
              <div>
                <div class="flex items-center gap-2">
                  <h4 class="font-bold text-xs text-zinc-900">${a.title}</h4>
                  <span class="text-[9px] uppercase font-bold px-1.5 py-0.5 rounded ${
                    isCrit ? 'bg-rose-600 text-white' : 'bg-amber-500 text-white'
                  }">${a.severity}</span>
                </div>
                <p class="text-xs text-zinc-600 mt-0.5">${a.message}</p>
                <p class="text-[10px] text-zinc-400 mt-1 font-mono">${a.created_at.slice(0, 19).replace('T', ' ')}</p>
              </div>
            </div>

            <div>
              ${!a.is_read ? `
                <button onclick="markAlertRead(${a.id})" class="px-2.5 py-1 bg-white hover:bg-zinc-100 border text-zinc-600 font-semibold rounded-lg text-[10px]">
                  Dismiss
                </button>
              ` : `
                <span class="text-[10px] text-zinc-400">Read</span>
              `}
            </div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

async function markAlertRead(notifId) {
  try {
    await api(`/notifications/${notifId}/read`, 'POST');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function markAllAlertsRead() {
  try {
    await api('/notifications/read-all', 'POST');
    showToast('info', 'Notifications dismissed');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

async function triggerAlertsScan() {
  showToast('info', 'Scanning stock levels...');
  try {
    await api('/notifications/scan', 'POST');
    showToast('success', 'Scan complete');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// MODULE 10: ANALYTICS & REPORTS
// =========================================================================

async function renderAnalyticsTab(container) {
  const data = await api('/analytics/overview');

  container.innerHTML = `
    <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm mb-6 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div>
        <h3 class="font-bold text-zinc-900 text-sm">Reports & Data Exports (₹)</h3>
        <p class="text-xs text-zinc-500">Download formatted CSV reports</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button onclick="exportSalesCSV()" class="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-600 font-semibold text-xs rounded-xl transition-colors">
          Sales CSV
        </button>
        <button onclick="exportInventoryCSV()" class="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-600 font-semibold text-xs rounded-xl transition-colors">
          Stock CSV
        </button>
        <button onclick="exportForecastsCSV()" class="px-3 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-sm transition-colors">
          Forecasts CSV
        </button>
      </div>
    </div>

    <div class="bg-white rounded-2xl border border-zinc-200 shadow-sm p-5 mb-6">
      <h3 class="text-sm font-bold text-zinc-900 mb-3">Item Revenue & Profit Contribution (₹)</h3>
      <div class="overflow-x-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b">
            <tr>
              <th class="py-2.5 px-3">Item</th>
              <th class="py-2.5 px-3">Category</th>
              <th class="py-2.5 px-3 text-right">Units</th>
              <th class="py-2.5 px-3 text-right">Revenue (₹)</th>
              <th class="py-2.5 px-3 text-right">Cost (₹)</th>
              <th class="py-2.5 px-3 text-right">Profit (₹)</th>
              <th class="py-2.5 px-3 text-right">Margin %</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-zinc-100">
            ${data.top_products.map(p => {
              const margin = p.total_revenue > 0 ? ((p.gross_profit / p.total_revenue) * 100).toFixed(1) : '0.0';
              return `
                <tr class="hover:bg-zinc-50">
                  <td class="py-2.5 px-3 font-semibold text-zinc-900">${p.name}</td>
                  <td class="py-2.5 px-3 text-zinc-600">${p.category}</td>
                  <td class="py-2.5 px-3 text-right font-bold text-zinc-600">${p.units_sold}</td>
                  <td class="py-2.5 px-3 text-right font-bold text-zinc-900">₹${Number(p.total_revenue).toFixed(2)}</td>
                  <td class="py-2.5 px-3 text-right text-zinc-500">₹${Number(p.total_cogs).toFixed(2)}</td>
                  <td class="py-2.5 px-3 text-right font-bold text-emerald-600">₹${Number(p.gross_profit).toFixed(2)}</td>
                  <td class="py-2.5 px-3 text-right font-semibold text-emerald-700">${margin}%</td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function exportForecastsCSV() {
  window.open('/api/analytics/export/forecasts-csv', '_blank');
}

// =========================================================================
// MODULE 11: SETTINGS
// =========================================================================

async function renderSettingsTab(container) {
  let payCfg = { gateway: 'razorpay', upi_configured: false, webhook_configured: false, mode: 'unconfigured', key_id: '' };
  let otpCfg = await loadOtpConfig(true);
  try {
    payCfg = await api('/settings/payment');
  } catch (e) {}

  container.innerHTML = `
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div class="lg:col-span-5 space-y-5">
        <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
          <h3 class="font-bold text-zinc-900 text-sm mb-3">User Profile</h3>
          <div class="space-y-2 text-xs">
            <div>
              <label class="text-zinc-400 block text-[11px]">Name</label>
              <p class="font-semibold text-zinc-900 text-sm">${escapeHtml(state.user.full_name)}</p>
            </div>
            <div>
              <label class="text-zinc-400 block text-[11px]">Username</label>
              <p class="font-semibold text-zinc-900">${escapeHtml(state.user.username)}</p>
            </div>
            <div>
              <label class="text-zinc-400 block text-[11px]">Role</label>
              <span class="inline-block px-2 py-0.5 rounded font-bold uppercase text-[10px] mt-0.5 ${
                state.user.role === 'admin' ? 'bg-purple-100 text-purple-700' : 'bg-emerald-100 text-emerald-700'
              }">
                ${escapeHtml(state.user.role)}
              </span>
            </div>
          </div>
        </div>

        <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
          <div class="flex items-center justify-between mb-2">
            <h3 class="font-bold text-zinc-900 text-sm">Razorpay UPI Payment Gateway</h3>
            <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full ${
              payCfg.mode === 'live' ? 'badge-success' : payCfg.mode === 'test' ? 'badge-info' : 'badge-warning'
            }">
              ${payCfg.mode === 'live' ? 'Live Mode' : payCfg.mode === 'test' ? 'Test Mode' : 'Not Configured'}
            </span>
          </div>
          <p class="text-[11px] text-zinc-500 mb-3">
            Accepts real-time UPI Intent and UPI QR payments through Razorpay. API secrets are managed exclusively on the backend server via environment variables.
          </p>
          <div class="text-xs bg-zinc-50 p-3 rounded-xl border border-zinc-200 space-y-2">
            <div class="flex justify-between gap-2">
              <span class="text-zinc-500">Razorpay Key ID:</span>
              <span class="font-mono font-semibold text-zinc-900">${payCfg.key_id ? escapeHtml(payCfg.key_id) : 'Not set'}</span>
            </div>
            <div class="flex justify-between gap-2">
              <span class="text-zinc-500">Key Secret:</span>
              <span class="font-semibold ${payCfg.upi_configured ? 'text-emerald-700' : 'text-amber-700'}">
                ${payCfg.upi_configured ? 'Configured on server' : 'Missing RAZORPAY_KEY_SECRET'}
              </span>
            </div>
            <div class="flex justify-between gap-2">
              <span class="text-zinc-500">Webhook Secret:</span>
              <span class="font-semibold ${payCfg.webhook_configured ? 'text-emerald-700' : 'text-amber-700'}">
                ${payCfg.webhook_configured ? 'Configured' : 'Missing RAZORPAY_WEBHOOK_SECRET'}
              </span>
            </div>
            <div class="flex justify-between gap-2 pt-1 border-t border-zinc-200/80">
              <span class="text-zinc-500">Webhook URL:</span>
              <span class="font-mono text-[11px] text-zinc-800">/api/webhooks/razorpay</span>
            </div>
          </div>
          ${!payCfg.upi_configured ? `
            <p class="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-xl p-2.5 mt-3">
              Set <span class="font-mono font-semibold">RAZORPAY_KEY_ID</span>, <span class="font-mono font-semibold">RAZORPAY_KEY_SECRET</span>, and <span class="font-mono font-semibold">RAZORPAY_WEBHOOK_SECRET</span> in your server <span class="font-mono">.env</span> file and restart the server to enable UPI checkout.
            </p>
          ` : ''}
        </div>

        <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
          <div class="flex items-center justify-between mb-2">
            <h3 class="font-bold text-zinc-900 text-sm">OTP Delivery Provider</h3>
            <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full ${otpCfg.otp_configured ? 'badge-success' : 'badge-warning'}">
              ${otpCfg.otp_configured ? 'Configured' : 'Not Configured'}
            </span>
          </div>
          <p class="text-[11px] text-zinc-500 mb-3">
            Used for 6-digit single-use OTP verification on Customer Sign In, Registration, Staff Sign In, and Password Reset.
          </p>
          <div class="text-xs bg-zinc-50 p-3 rounded-xl border border-zinc-200 space-y-2">
            <div class="flex justify-between gap-2">
              <span class="text-zinc-500">Email OTP (SMTP):</span>
              <span class="font-semibold ${otpCfg.channels?.email ? 'text-emerald-700' : 'text-amber-700'}">
                ${otpCfg.channels?.email ? 'Configured' : 'Missing SMTP_* env vars'}
              </span>
            </div>
            <div class="flex justify-between gap-2">
              <span class="text-zinc-500">SMS OTP (Twilio):</span>
              <span class="font-semibold ${otpCfg.channels?.sms ? 'text-emerald-700' : 'text-amber-700'}">
                ${otpCfg.channels?.sms ? 'Configured' : 'Missing TWILIO_* env vars'}
              </span>
            </div>
          </div>
          ${!otpCfg.otp_configured ? `
            <p class="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-xl p-2.5 mt-3">
              Configure <span class="font-mono">SMTP_HOST</span>, <span class="font-mono">SMTP_PORT</span>, <span class="font-mono">SMTP_USER</span>, <span class="font-mono">SMTP_PASSWORD</span>, <span class="font-mono">SMTP_FROM_EMAIL</span> (or <span class="font-mono">TWILIO_ACCOUNT_SID</span>, <span class="font-mono">TWILIO_AUTH_TOKEN</span>, <span class="font-mono">TWILIO_FROM_NUMBER</span>) in <span class="font-mono">.env</span>.
            </p>
          ` : ''}
        </div>

        <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
          <h3 class="font-bold text-zinc-900 text-sm mb-3">Update Password</h3>
          <form onsubmit="handleChangePassword(event)" class="space-y-3">
            <div>
              <label class="block text-xs font-semibold text-zinc-600 mb-1">Current Password</label>
              <input type="password" id="old-pwd" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-600 mb-1">New Password (min 6 chars)</label>
              <input type="password" id="new-pwd" minlength="6" required class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
            </div>
            <button type="submit" class="w-full py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold rounded-xl text-xs transition-colors">
              Update Password
            </button>
          </form>
        </div>
      </div>

      <div class="lg:col-span-7 bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col">
        <div class="border-b border-zinc-100 pb-3 mb-4 flex items-center justify-between">
          <div>
            <h3 class="font-bold text-zinc-900 text-sm">Batch Sales CSV Import (₹)</h3>
            <p class="text-xs text-zinc-500">Import daily sales in Indian Rupees</p>
          </div>
          <a href="/api/import/template" target="_blank"
            class="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-600 font-semibold text-xs rounded-xl transition-colors">
            Sample CSV
          </a>
        </div>

        <div class="mb-3">
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Upload CSV</label>
          <input type="file" id="csv-file-input" accept=".csv" onchange="handleCSVFileSelect(event)"
            class="w-full text-xs text-zinc-500 file:mr-3 file:py-1.5 file:px-3 file:rounded-xl file:border-0 file:text-xs file:font-semibold file:bg-zinc-100 file:text-zinc-900 hover:file:bg-zinc-200">
        </div>

        <div class="mb-3 flex-1">
          <label class="block text-xs font-semibold text-zinc-600 mb-1">Or Paste CSV</label>
          <textarea id="csv-text-area" rows="6" placeholder="date,sku,quantity,selling_price&#10;2026-11-01,SKU-MLK-01,30,64.00"
            class="w-full font-mono text-xs p-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10"></textarea>
        </div>

        <button onclick="submitCSVImport()" class="w-full py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-bold rounded-xl text-xs shadow-sm transition-colors">
          Import Sales Data
        </button>
      </div>
    </div>
  `;
}

async function handleSavePaymentSettings(e) {
  e.preventDefault();
  const shop_upi_id = (document.getElementById('shop-upi-id')?.value || '').trim();
  const shop_upi_name = (document.getElementById('shop-upi-name')?.value || '').trim();
  const upi_instructions = (document.getElementById('shop-upi-instructions')?.value || '').trim();

  try {
    const res = await api('/settings/payment', 'PUT', { shop_upi_id, shop_upi_name, upi_instructions });
    showToast('success', res.message || 'UPI settings saved');
    loadActiveTabContent();
  } catch (err) {
    showToast('error', err.message || 'Failed to save UPI settings');
  }
}

async function handleChangePassword(e) {
  e.preventDefault();
  const old_password = document.getElementById('old-pwd').value;
  const new_password = document.getElementById('new-pwd').value;

  try {
    await api('/auth/change-password', 'POST', { old_password, new_password });
    showToast('success', 'Password updated!');
    document.getElementById('old-pwd').value = '';
    document.getElementById('new-pwd').value = '';
  } catch (err) {
    showToast('error', err.message);
  }
}

function handleCSVFileSelect(e) {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = (event) => {
    document.getElementById('csv-text-area').value = event.target.result;
  };
  reader.readAsText(file);
}

async function submitCSVImport() {
  const text = document.getElementById('csv-text-area')?.value.trim();
  if (!text) {
    showToast('warning', 'Please provide CSV content');
    return;
  }
  try {
    const res = await api('/import/sales-csv', 'POST', { raw_csv: text });
    showToast('success', res.message);
  } catch (err) {
    showToast('error', err.message);
  }
}

// =========================================================================
// AESTHETIC & MINIMAL AUTHENTICATION (SIGN IN, SIGN UP, FORGOT PASSWORD)
// =========================================================================

function renderLandingView() {
  return `
    <div id="toast-container" class="fixed top-5 right-5 z-50 flex flex-col gap-2"></div>
    <div class="min-h-screen bg-[#FAFAFA] flex flex-col justify-between p-4 sm:p-6 lg:p-10 selection:bg-zinc-200 selection:text-zinc-900">
      <header class="max-w-4xl w-full mx-auto flex items-center justify-between">
        <div class="flex items-center gap-2.5">
          <div class="w-9 h-9 rounded-xl bg-zinc-900 flex items-center justify-center text-white font-bold text-base shadow-sm">
            Q
          </div>
          <div>
            <span class="font-bold text-zinc-900 text-lg tracking-tight">Quickstock</span>
            <span class="hidden sm:inline-block ml-2 text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 border border-zinc-200">
              Online Shop & Store Operations
            </span>
          </div>
        </div>
      </header>

      <main class="max-w-4xl w-full mx-auto my-auto py-8">
        <div class="text-center max-w-xl mx-auto mb-8">
          <h1 class="text-2xl sm:text-3xl font-bold text-zinc-900 tracking-tight">Welcome to Quickstock</h1>
          <p class="text-xs sm:text-sm text-zinc-500 mt-2">
            Choose how you would like to continue — shop our available store products online or sign in to manage store operations.
          </p>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
          <!-- Choice 1: Customer Storefront -->
          <div class="bg-white rounded-3xl border border-zinc-200 shadow-sm p-7 flex flex-col justify-between gap-6 hover:border-zinc-300 transition-colors">
            <div>
              <div class="flex items-center justify-between mb-4">
                <div class="w-11 h-11 rounded-2xl bg-zinc-100 border border-zinc-200 flex items-center justify-center text-zinc-900">
                  <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z"/></svg>
                </div>
                <span class="text-[10px] font-bold uppercase tracking-wider px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                  Customer Storefront
                </span>
              </div>
              <h2 class="text-lg font-bold text-zinc-900">Shop as a Customer</h2>
              <p class="text-xs text-zinc-500 leading-relaxed mt-1.5">
                Browse in-stock daily essentials, manage your shopping cart, enter delivery details, pay with Cash on Delivery or UPI, and track your orders.
              </p>
            </div>

            <div class="space-y-2.5">
              <button type="button" id="btn-landing-customer" onclick="enterCustomerStore('catalog')"
                class="w-full py-3 px-4 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl shadow-sm transition-all flex items-center justify-between">
                <span>Shop as a Customer</span>
                <span>→</span>
              </button>
              <button type="button" onclick="enterCustomerStore('orders')"
                class="w-full py-2 px-4 bg-zinc-50 hover:bg-zinc-100 text-zinc-700 font-semibold text-xs rounded-xl border border-zinc-200 transition-colors">
                Track My Orders
              </button>
            </div>
          </div>

          <!-- Choice 2: Shop Owner / Staff Portal -->
          <div class="bg-white rounded-3xl border border-zinc-200 shadow-sm p-7 flex flex-col justify-between gap-6 hover:border-zinc-300 transition-colors">
            <div>
              <div class="flex items-center justify-between mb-4">
                <div class="w-11 h-11 rounded-2xl bg-zinc-900 flex items-center justify-center text-white">
                  <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"/></svg>
                </div>
                <span class="text-[10px] font-bold uppercase tracking-wider px-2.5 py-1 rounded-full bg-zinc-100 text-zinc-700 border border-zinc-200">
                  Authorized Team
                </span>
              </div>
              <h2 class="text-lg font-bold text-zinc-900">Shop Owner / Staff Sign In</h2>
              <p class="text-xs text-zinc-500 leading-relaxed mt-1.5">
                Sign in with your authorized store account to manage products, inventory, POS billing, online customer orders, suppliers, and demand forecasts.
              </p>
            </div>

            <div class="space-y-2.5">
              <button type="button" id="btn-landing-staff" onclick="enterStaffPortal()"
                class="w-full py-3 px-4 bg-white hover:bg-zinc-50 text-zinc-900 font-semibold text-xs rounded-xl border border-zinc-300 shadow-xs transition-all flex items-center justify-between">
                <span>Shop Owner / Staff Sign In</span>
                <span>→</span>
              </button>
              <p class="text-[11px] text-center text-zinc-400">
                Role-protected operations dashboard
              </p>
            </div>
          </div>
        </div>
      </main>

      <footer class="max-w-4xl w-full mx-auto text-center text-[11px] text-zinc-400 font-mono">
        Quickstock Platform
      </footer>
    </div>
  `;
}

function renderAuthView() {
  const ch = state.staffOtpChallenge;
  const cd = getOtpCooldownRemaining(ch);

  return `
    <div id="toast-container" class="fixed top-5 right-5 z-50 flex flex-col gap-2"></div>
    <div class="min-h-screen bg-[#FAFAFA] flex items-center justify-center p-4 selection:bg-zinc-200 selection:text-zinc-900">
      <div class="max-w-md w-full bg-white rounded-3xl shadow-xl shadow-zinc-200/50 p-7 md:p-8 border border-zinc-200 animate-in fade-in zoom-in-95 duration-200">

        <div class="flex items-center justify-between mb-5 text-xs">
          <button type="button" onclick="enterLandingView()"
            class="text-zinc-500 hover:text-zinc-900 font-semibold transition-colors">
            ← Back to Home
          </button>
          <span class="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 border border-zinc-200">
            Staff Only
          </span>
        </div>

        <!-- Header & Branding -->
        <div class="text-center mb-5">
          <div class="w-11 h-11 rounded-2xl bg-zinc-900 flex items-center justify-center text-white font-bold text-lg mx-auto mb-3 shadow-md border border-zinc-200">
            Q
          </div>
          <h2 class="text-xl font-bold text-zinc-900 tracking-tight">Quickstock Team Portal</h2>
          <p class="text-xs text-zinc-500 mt-0.5">Shop Owner & Staff Sign In</p>
        </div>

        <!-- Auth Mode Selector Tabs -->
        <div class="flex p-1 bg-zinc-100 rounded-xl mb-5 text-xs font-semibold">
          <button onclick="setAuthMode('login')"
            class="flex-1 py-1.5 rounded-lg transition-all ${state.authMode === 'login' ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-500 hover:text-zinc-900'}">
            Sign In
          </button>
          <button onclick="setAuthMode('signup')"
            class="flex-1 py-1.5 rounded-lg transition-all ${state.authMode === 'signup' ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-500 hover:text-zinc-900'}">
            Register Staff
          </button>
          <button onclick="setAuthMode('forgot')"
            class="flex-1 py-1.5 rounded-lg transition-all ${state.authMode === 'forgot' ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-500 hover:text-zinc-900'}">
            Forgot Password?
          </button>
        </div>

        ${state.authError ? `
          <div class="mb-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
            ${escapeHtml(state.authError)}
          </div>
        ` : ''}

        <!-- Form 1: Sign In -->
        ${state.authMode === 'login' ? (
          ch && ch.purpose === 'staff_login' ? `
            <form onsubmit="handleStaffVerifyOtpLogin(event)" class="space-y-3.5">
              <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs text-zinc-700 space-y-1">
                <p class="font-semibold text-zinc-900">Enter 6-Digit Verification Code</p>
                <p class="text-[11px]">${escapeHtml(ch.message)}</p>
                <p class="text-[10px] text-zinc-500">Single-use code expires in 5 minutes (max 5 attempts).</p>
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-600 mb-1">6-Digit OTP Code *</label>
                <input type="text" id="staff-otp-code" required maxlength="6" inputmode="numeric" pattern="\\d{6}" placeholder="123456"
                  class="w-full text-center tracking-[0.35em] font-mono text-sm py-2.5 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
              </div>
              <button type="submit" ${state.authSubmitting ? 'disabled' : ''}
                class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold rounded-xl text-xs shadow-md transition-all">
                ${state.authSubmitting ? 'Verifying...' : 'Verify OTP & Sign In'}
              </button>
              <div class="flex items-center justify-between text-[11px] pt-1">
                <button type="button" onclick="state.staffOtpChallenge = null; state.authError = null; renderApp();"
                  class="text-zinc-500 hover:text-zinc-900 font-semibold">← Back</button>
                <button type="button" onclick="handleResendOtp('staff')" ${cd > 0 ? 'disabled' : ''}
                  class="text-zinc-800 hover:underline font-semibold disabled:text-zinc-400">
                  ${cd > 0 ? `Resend in ${cd}s` : 'Resend Code'}
                </button>
              </div>
            </form>
          ` : `
            <div class="space-y-3.5">
              <div class="flex items-center justify-between text-[11px] bg-zinc-50 p-2 rounded-xl border border-zinc-200">
                <span class="text-zinc-600 font-medium">Sign-in method:</span>
                <div class="flex gap-1.5">
                  <button type="button" onclick="setStaffLoginViaOtp(false)"
                    class="px-2.5 py-1 rounded-lg font-semibold ${!state.staffLoginViaOtp ? 'bg-zinc-900 text-white' : 'text-zinc-600 hover:bg-zinc-200'}">
                    Password${state.otpConfig.otp_configured ? ' + OTP' : ''}
                  </button>
                  <button type="button" onclick="setStaffLoginViaOtp(true)"
                    class="px-2.5 py-1 rounded-lg font-semibold ${state.staffLoginViaOtp ? 'bg-zinc-900 text-white' : 'text-zinc-600 hover:bg-zinc-200'}">
                    OTP Code
                  </button>
                </div>
              </div>

              ${state.staffLoginViaOtp ? `
                ${renderOtpMissingBannerHtml()}
                <form onsubmit="handleStaffRequestLoginOtp(event)" class="space-y-3.5">
                  <div>
                    <label class="block text-xs font-semibold text-zinc-600 mb-1">Registered Email or Mobile Number *</label>
                    <input type="text" id="staff-otp-ident" required placeholder="owner@store.com or 9876543210"
                      class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
                  </div>
                  <button type="submit" ${state.authSubmitting ? 'disabled' : ''}
                    class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold rounded-xl text-xs shadow-md transition-all">
                    ${state.authSubmitting ? 'Sending Code...' : 'Send Sign-In OTP'}
                  </button>
                </form>
              ` : `
                <form onsubmit="handleManualLogin(event)" class="space-y-3.5">
                  <div>
                    <label class="block text-xs font-semibold text-zinc-600 mb-1">Username or Email</label>
                    <input type="text" id="auth-username" required autocomplete="username" placeholder="Enter username or email"
                      class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
                  </div>
                  <div>
                    <div class="flex justify-between items-center mb-1">
                      <label class="text-xs font-semibold text-zinc-600">Password</label>
                      <button type="button" onclick="setAuthMode('forgot')" class="text-[11px] text-zinc-900 hover:underline">Forgot password?</button>
                    </div>
                    <input type="password" id="auth-password" required autocomplete="current-password" placeholder="Enter password"
                      class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
                  </div>
                  <button type="submit" ${state.authSubmitting ? 'disabled' : ''}
                    class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold rounded-xl text-xs shadow-md transition-all">
                    ${state.authSubmitting ? 'Signing In...' : 'Sign In to Operations Dashboard'}
                  </button>
                </form>
              `}
            </div>
          `
        ) : ''}

        <!-- Form 2: Register Staff Account -->
        ${state.authMode === 'signup' ? `
          <form onsubmit="handleManualSignup(event)" class="space-y-3">
            <div>
              <label class="block text-xs font-semibold text-zinc-600 mb-1">Full Name *</label>
              <input type="text" id="signup-fullname" required placeholder="e.g. Vikram Sharma"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-600 mb-1">Username *</label>
              <input type="text" id="signup-username" required placeholder="vikram"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-600 mb-1">Email Address *</label>
              <input type="email" id="signup-email" required placeholder="vikram@store.com"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-600 mb-1">Password (min 6 characters) *</label>
              <input type="password" id="signup-password" minlength="6" required placeholder="••••••••"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
            </div>
            <input type="hidden" id="signup-role" value="staff">
            <button type="submit" ${state.authSubmitting ? 'disabled' : ''}
              class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold rounded-xl text-xs shadow-md shadow-zinc-900/10 transition-all">
              ${state.authSubmitting ? 'Creating Account...' : 'Create Staff Account'}
            </button>
          </form>
        ` : ''}

        <!-- Form 3: OTP-Verified Forgot Password -->
        ${state.authMode === 'forgot' ? (
          ch && ch.purpose === 'password_reset' ? `
            <form onsubmit="handleStaffResetPasswordWithOtp(event)" class="space-y-3.5">
              <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs text-zinc-700 space-y-1">
                <p class="font-semibold text-zinc-900">Verify OTP & Reset Password</p>
                <p class="text-[11px]">${escapeHtml(ch.message)}</p>
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-600 mb-1">6-Digit OTP Code *</label>
                <input type="text" id="staff-reset-otp" required maxlength="6" inputmode="numeric" pattern="\\d{6}" placeholder="123456"
                  class="w-full text-center tracking-[0.35em] font-mono text-sm py-2 px-3 rounded-xl border border-zinc-200">
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-600 mb-1">New Password (min 6 characters) *</label>
                <input type="password" id="forgot-new-pwd" minlength="6" required placeholder="New password"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-600 mb-1">Confirm New Password *</label>
                <input type="password" id="forgot-confirm-pwd" minlength="6" required placeholder="Confirm new password"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
              </div>
              <button type="submit" ${state.authSubmitting ? 'disabled' : ''}
                class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold rounded-xl text-xs shadow-md transition-all">
                ${state.authSubmitting ? 'Resetting Password...' : 'Verify OTP & Reset Password'}
              </button>
              <div class="flex items-center justify-between text-[11px]">
                <button type="button" onclick="state.staffOtpChallenge = null; state.authError = null; renderApp();"
                  class="text-zinc-500 hover:text-zinc-900 font-semibold">← Request New Code</button>
                <button type="button" onclick="handleResendOtp('staff')" ${cd > 0 ? 'disabled' : ''}
                  class="text-zinc-800 hover:underline font-semibold disabled:text-zinc-400">
                  ${cd > 0 ? `Resend in ${cd}s` : 'Resend Code'}
                </button>
              </div>
            </form>
          ` : `
            <div class="space-y-3.5">
              ${renderOtpMissingBannerHtml()}
              <form onsubmit="handleStaffRequestResetOtp(event)" class="space-y-3.5">
                <div>
                  <label class="block text-xs font-semibold text-zinc-600 mb-1">Registered Email or Mobile Number *</label>
                  <input type="text" id="forgot-identity" required placeholder="Enter registered email or phone"
                    class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10 focus:border-zinc-900">
                </div>
                <button type="submit" ${state.authSubmitting ? 'disabled' : ''}
                  class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold rounded-xl text-xs shadow-md transition-all">
                  ${state.authSubmitting ? 'Sending Reset OTP...' : 'Send Password Reset OTP'}
                </button>
              </form>
            </div>
          `
        ) : ''}

        <!-- Footer -->
        <p class="text-center text-[11px] text-zinc-400 mt-6 font-mono">
          Quickstock Operations
        </p>
      </div>
    </div>
  `;
}

async function handleStaffRequestLoginOtp(e) {
  e.preventDefault();
  const identity = (document.getElementById('staff-otp-ident')?.value || '').trim();
  if (!identity) return;
  state.authSubmitting = true;
  state.authError = null;
  renderApp();
  try {
    const res = await api('/auth/otp/request', 'POST', { identity, purpose: 'staff_login' });
    state.authSubmitting = false;
    state.staffOtpChallenge = {
      challenge_token: res.challenge_token,
      purpose: 'staff_login',
      channel: res.channel || 'email',
      message: res.message,
      cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
    };
    showToast('info', res.message);
    renderApp();
  } catch (err) {
    state.authSubmitting = false;
    state.authError = err.message || 'Could not send OTP';
    showToast('error', state.authError);
    renderApp();
  }
}

async function handleStaffVerifyOtpLogin(e) {
  e.preventDefault();
  const code = (document.getElementById('staff-otp-code')?.value || '').trim();
  const ch = state.staffOtpChallenge;
  if (!ch || !code) return;
  state.authSubmitting = true;
  state.authError = null;
  renderApp();
  try {
    const res = await api('/auth/otp/verify', 'POST', { challenge_token: ch.challenge_token, code });
    state.authSubmitting = false;
    state.staffOtpChallenge = null;
    state.token = res.token;
    state.user = res.user;
    state.viewMode = 'app';
    localStorage.setItem('stocksense_token', res.token);
    localStorage.setItem('stocksense_user', JSON.stringify(res.user));
    showToast('success', `Welcome, ${res.user.full_name}`);
    renderApp();
  } catch (err) {
    state.authSubmitting = false;
    state.authError = err.message || 'Invalid verification code';
    showToast('error', state.authError);
    renderApp();
  }
}

async function handleStaffRequestResetOtp(e) {
  e.preventDefault();
  const identity = (document.getElementById('forgot-identity')?.value || '').trim();
  if (!identity) return;
  state.authSubmitting = true;
  state.authError = null;
  renderApp();
  try {
    const res = await api('/auth/otp/request', 'POST', { identity, purpose: 'password_reset' });
    state.authSubmitting = false;
    state.staffOtpChallenge = {
      challenge_token: res.challenge_token,
      purpose: 'password_reset',
      channel: res.channel || 'email',
      message: res.message,
      cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
    };
    showToast('info', res.message);
    renderApp();
  } catch (err) {
    state.authSubmitting = false;
    state.authError = err.message || 'Could not send reset OTP';
    showToast('error', state.authError);
    renderApp();
  }
}

async function handleStaffResetPasswordWithOtp(e) {
  e.preventDefault();
  const code = (document.getElementById('staff-reset-otp')?.value || '').trim();
  const newPwd = document.getElementById('forgot-new-pwd')?.value || '';
  const confirmPwd = document.getElementById('forgot-confirm-pwd')?.value || '';
  if (newPwd !== confirmPwd) {
    state.authError = 'New passwords do not match.';
    renderApp();
    return;
  }
  const ch = state.staffOtpChallenge;
  if (!ch) return;
  state.authSubmitting = true;
  state.authError = null;
  renderApp();
  try {
    const res = await api('/auth/otp/reset-password', 'POST', {
      challenge_token: ch.challenge_token,
      code,
      new_password: newPwd
    });
    state.authSubmitting = false;
    state.staffOtpChallenge = null;
    state.authMode = 'login';
    showToast('success', res.message || 'Password reset successfully!');
    renderApp();
  } catch (err) {
    state.authSubmitting = false;
    state.authError = err.message || 'Could not reset password';
    showToast('error', state.authError);
    renderApp();
  }
}

async function handleResendOtp(portal) {
  const isCust = portal === 'customer';
  const ch = isCust ? state.customerOtpChallenge : state.staffOtpChallenge;
  if (!ch || !ch.challenge_token) return;
  const endpoint = isCust ? '/store/auth/otp/resend' : '/auth/otp/resend';
  try {
    const res = await fetch(`/api${endpoint}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ challenge_token: ch.challenge_token })
    }).then(async r => {
      const data = await r.json();
      if (!r.ok || data.success === false) {
        if (data.retry_after_seconds) {
          ch.cooldownUntil = Date.now() + (data.retry_after_seconds * 1000);
        }
        throw new Error(data.error || 'Could not resend code');
      }
      return data;
    });
    ch.cooldownUntil = Date.now() + ((res.resend_after_seconds || 30) * 1000);
    showToast('info', res.message || 'Verification code resent.');
    if (isCust) renderCustomerAccountView();
    else renderApp();
  } catch (err) {
    showToast('error', err.message || 'Could not resend code');
    if (isCust) renderCustomerAccountView();
    else renderApp();
  }
}

async function handleManualLogin(e) {
  e.preventDefault();
  const u = document.getElementById('auth-username').value.trim();
  const p = document.getElementById('auth-password').value;
  await login(u, p);
}

async function handleManualSignup(e) {
  e.preventDefault();
  const fullName = document.getElementById('signup-fullname').value.trim();
  const username = document.getElementById('signup-username').value.trim();
  const role = (document.getElementById('signup-role')?.value || 'staff').trim();
  const email = document.getElementById('signup-email').value.trim();
  const password = document.getElementById('signup-password').value;

  await registerUser(username, email, password, fullName, role);
}

// =========================================================================
// MODULE 12: STAFF ONLINE ORDER MANAGEMENT
// =========================================================================

const ORDER_STATUS_META = {
  pending: { label: 'Pending', badge: 'badge-warning', next: 'confirmed', nextLabel: 'Confirm Order' },
  confirmed: { label: 'Confirmed', badge: 'badge-info', next: 'processing', nextLabel: 'Start Processing' },
  processing: { label: 'Processing', badge: 'badge-info', next: 'ready', nextLabel: 'Mark Ready' },
  ready: { label: 'Ready', badge: 'badge-success', next: 'completed', nextLabel: 'Complete Order' },
  completed: { label: 'Completed', badge: 'badge-success', next: null, nextLabel: null },
  cancelled: { label: 'Cancelled', badge: 'badge-critical', next: null, nextLabel: null }
};

function renderOrderStatusBadge(status) {
  const meta = ORDER_STATUS_META[status] || { label: status, badge: 'badge-info' };
  return `<span class="inline-block px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wide ${meta.badge}">${escapeHtml(meta.label)}</span>`;
}

const PAYMENT_STATUS_META = {
  PENDING: { label: 'PENDING', badge: 'badge-warning' },
  PROCESSING: { label: 'PROCESSING', badge: 'badge-info' },
  PAID: { label: 'PAID', badge: 'badge-success' },
  FAILED: { label: 'FAILED', badge: 'badge-danger' },
  CANCELLED: { label: 'CANCELLED', badge: 'bg-zinc-100 text-zinc-600' },
  REFUNDED: { label: 'REFUNDED', badge: 'badge-info' }
};

function normalizePaymentStatus(status, orderStatus) {
  const s = (status || '').toUpperCase();
  if (PAYMENT_STATUS_META[s]) return s;
  if (orderStatus === 'cancelled') return 'CANCELLED';
  return 'PENDING';
}

function renderPaymentStatusBadge(status, orderStatus) {
  const norm = normalizePaymentStatus(status, orderStatus);
  const meta = PAYMENT_STATUS_META[norm] || { label: norm, badge: 'badge-info' };
  return `<span class="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wide ${meta.badge}">${escapeHtml(meta.label)}</span>`;
}

function formatPaymentMethodLabel(method) {
  if (method === 'cod') return 'Cash on Delivery (COD)';
  if (method === 'upi') return 'UPI (Razorpay)';
  return 'Not specified';
}

function formatPaymentStatusLabel(status, method, orderStatus) {
  const norm = normalizePaymentStatus(status, orderStatus);
  if (method === 'cod' && norm === 'PENDING') return 'PENDING (Pay on Delivery)';
  return norm;
}

function getOrderTrackingToken(orderNumber, fallbackToken = '') {
  if (fallbackToken) return fallbackToken;
  const saved = (state.customerOrders || []).find(o => o.order_number === orderNumber);
  return saved ? saved.tracking_token : '';
}

function renderOrderAddressHtml(order) {
  const hasAddress = order.delivery_street || order.customer_phone || order.delivery_city || order.delivery_state || order.delivery_pin_code;
  if (!hasAddress) {
    return `<p class="text-[11px] text-zinc-400">No delivery address recorded (legacy order).</p>`;
  }
  const cityStatePin = [
    [order.delivery_city, order.delivery_state].filter(Boolean).join(', '),
    order.delivery_pin_code
  ].filter(Boolean).join(' - ');

  return `
    <div class="text-xs text-zinc-600 space-y-0.5">
      ${order.customer_phone ? `<p>Phone: <span class="font-mono font-semibold text-zinc-800">${escapeHtml(order.customer_phone)}</span></p>` : ''}
      ${order.delivery_street ? `<p class="text-zinc-700">${escapeHtml(order.delivery_street)}</p>` : ''}
      ${cityStatePin ? `<p class="text-zinc-700">${escapeHtml(cityStatePin)}</p>` : ''}
    </div>
  `;
}

function renderUpiNextStepHtml(paymentInfo, totalAmount, orderOrCancelled) {
  const isOrderObj = orderOrCancelled && typeof orderOrCancelled === 'object';
  const order = isOrderObj ? orderOrCancelled : null;
  const isCancelled = isOrderObj ? order.status === 'cancelled' : Boolean(orderOrCancelled);
  const cfg = paymentInfo || state.storePaymentConfig || {};

  // Checkout preview mode (before order creation)
  if (!order) {
    if (isCancelled) return '';
    if (cfg.upi_configured) {
      return `
        <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs text-zinc-700 space-y-1">
          <div class="flex items-center justify-between gap-2">
            <p class="font-semibold text-zinc-900">Razorpay UPI Checkout Ready</p>
            <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full ${cfg.mode === 'live' ? 'badge-success' : 'badge-info'}">
              ${cfg.mode === 'live' ? 'Live' : 'Test Mode'}
            </span>
          </div>
          <p class="text-[11px] text-zinc-600">
            Pay <span class="font-bold text-zinc-900">₹${Number(totalAmount).toFixed(2)}</span> instantly via UPI Apps (Intent) or UPI QR after submitting your order.
          </p>
        </div>
      `;
    }
    return `
      <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs space-y-1">
        <p class="font-semibold">UPI Gateway Credentials Missing</p>
        <p class="text-[11px]">
          Online UPI payments require Razorpay API credentials on the server. Please select Cash on Delivery (COD) to place your order now, or contact the store administrator.
        </p>
      </div>
    `;
  }

  // Order-specific UPI status card (order confirmation & My Orders)
  const pmStatus = normalizePaymentStatus(order.payment_status, order.status);
  const trackingToken = escapeHtml(getOrderTrackingToken(order.order_number, order.tracking_token || ''));
  const safeOrderNo = escapeHtml(order.order_number);
  const banner = state.upiPaymentBanner && state.upiPaymentBanner.order_number === order.order_number
    ? state.upiPaymentBanner
    : null;
  const isBusy = state.upiPaymentProcessing === order.order_number;

  if (isBusy || (banner && banner.type === 'processing')) {
    return `
      <div class="p-3.5 rounded-xl bg-sky-50 border border-sky-200 text-sky-900 text-xs flex items-center gap-2.5">
        <span class="w-4 h-4 border-2 border-sky-700 border-t-transparent rounded-full animate-spin flex-shrink-0"></span>
        <div>
          <p class="font-bold">Verifying UPI Payment...</p>
          <p class="text-[11px] text-sky-800">${escapeHtml(banner?.message || 'Confirming payment signature and status with Razorpay server.')}</p>
        </div>
      </div>
    `;
  }

  if (pmStatus === 'PAID') {
    return `
      <div class="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs space-y-1">
        <div class="flex items-center justify-between gap-2">
          <p class="font-bold">UPI Payment Confirmed</p>
          ${renderPaymentStatusBadge('PAID')}
        </div>
        <p class="text-[11px]">
          Verified <span class="font-bold">₹${Number(order.total_amount).toFixed(2)}</span> via Razorpay UPI.
          ${order.razorpay_payment_id ? `Transaction ID: <span class="font-mono font-semibold">${escapeHtml(order.razorpay_payment_id)}</span>` : ''}
        </p>
      </div>
    `;
  }

  if (pmStatus === 'REFUNDED') {
    return `
      <div class="p-3.5 rounded-xl bg-zinc-50 border border-zinc-200 text-zinc-800 text-xs space-y-1">
        <div class="flex items-center justify-between gap-2">
          <p class="font-bold">UPI Payment Refunded</p>
          ${renderPaymentStatusBadge('REFUNDED')}
        </div>
        <p class="text-[11px] text-zinc-600">
          Refund initiated for ₹${Number(order.total_amount).toFixed(2)}.
          ${order.razorpay_refund_id ? `Refund ID: <span class="font-mono font-semibold">${escapeHtml(order.razorpay_refund_id)}</span>` : ''}
        </p>
      </div>
    `;
  }

  if (isCancelled || pmStatus === 'CANCELLED') {
    return '';
  }

  if (pmStatus === 'PROCESSING') {
    return `
      <div class="p-3.5 rounded-xl bg-sky-50 border border-sky-200 text-sky-900 text-xs space-y-2">
        <div class="flex items-center justify-between gap-2">
          <p class="font-bold">UPI Payment Processing</p>
          ${renderPaymentStatusBadge('PROCESSING')}
        </div>
        <p class="text-[11px]">
          Your bank/UPI provider is still processing ₹${Number(order.total_amount).toFixed(2)}. Once confirmed by Razorpay or webhook, this order updates to PAID automatically.
        </p>
        <div class="flex flex-wrap gap-2">
          <button type="button" onclick="syncOrderPayment('${safeOrderNo}', '${trackingToken}')"
            class="px-3 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-[11px] rounded-xl transition-colors">
            Check Payment Status
          </button>
        </div>
      </div>
    `;
  }

  const isFailed = pmStatus === 'FAILED';
  return `
    <div class="p-3.5 rounded-xl ${isFailed ? 'bg-rose-50 border-rose-200 text-rose-900' : 'bg-amber-50/80 border-amber-200 text-amber-900'} border text-xs space-y-2">
      <div class="flex items-center justify-between gap-2">
        <p class="font-bold">${isFailed ? 'UPI Payment Failed' : 'UPI Payment Pending'}</p>
        ${renderPaymentStatusBadge(pmStatus)}
      </div>
      <p class="text-[11px]">
        ${isFailed
          ? escapeHtml(order.payment_failure_reason || banner?.message || 'Your previous UPI attempt did not complete. Retry below without creating a duplicate order.')
          : escapeHtml(banner?.message || `Complete your UPI payment of ₹${Number(order.total_amount).toFixed(2)} using Razorpay UPI Intent or QR.`)}
      </p>
      ${trackingToken ? `
        <div class="flex flex-wrap gap-2 pt-0.5">
          <button type="button" onclick="retryOrderPayment('${safeOrderNo}', '${trackingToken}')"
            class="px-3 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-[11px] rounded-xl transition-colors">
            ${isFailed ? 'Retry UPI Payment' : 'Pay Now via UPI'}
          </button>
          <button type="button" onclick="syncOrderPayment('${safeOrderNo}', '${trackingToken}')"
            class="px-3 py-1.5 bg-white hover:bg-zinc-100 text-zinc-800 border border-zinc-200 font-semibold text-[11px] rounded-xl transition-colors">
            Refresh Payment Status
          </button>
        </div>
      ` : ''}
    </div>
  `;
}

async function renderOrdersTab(container) {
  const data = await api('/orders');
  state.staffOrders = data.orders || [];
  state.staffOrderCounts = data.status_counts || {};
  state.pendingOrdersCount = data.pending_count || 0;

  const totalCount = state.staffOrders.length;
  const statuses = ['pending', 'confirmed', 'processing', 'ready', 'completed', 'cancelled'];

  container.innerHTML = `
    <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm mb-5 flex flex-col gap-3">
      <div class="flex flex-wrap items-center gap-2">
        <button onclick="setStaffOrdersFilter('')"
          class="px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors ${!state.staffOrdersFilter ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-white text-zinc-600 border-zinc-200 hover:bg-zinc-50'}">
          All (${totalCount})
        </button>
        ${statuses.map(s => `
          <button onclick="setStaffOrdersFilter('${s}')"
            class="px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors ${state.staffOrdersFilter === s ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-white text-zinc-600 border-zinc-200 hover:bg-zinc-50'}">
            ${ORDER_STATUS_META[s].label} (${state.staffOrderCounts[s] || 0})
          </button>
        `).join('')}
      </div>

      <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-zinc-100">
        <div class="relative flex-1 min-w-[220px] max-w-sm">
          <svg class="w-3.5 h-3.5 text-zinc-400 absolute left-3 top-2.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
          <input type="text" id="staff-orders-search" value="${escapeHtml(state.staffOrdersSearch)}"
            oninput="handleStaffOrdersSearch(this.value)"
            placeholder="Search order #, customer, or payment ID..."
            class="w-full pl-8 pr-3 py-1.5 text-xs rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
        </div>
        <div class="flex items-center gap-2">
          <button onclick="loadActiveTabContent()" class="px-3 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 font-semibold text-xs rounded-xl transition-colors">
            Refresh
          </button>
          <button onclick="enterCustomerStore('catalog')" class="px-3 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors whitespace-nowrap">
            Customer Shop ↗
          </button>
        </div>
      </div>
    </div>

    <div id="staff-orders-list">
      ${renderStaffOrdersListHtml()}
    </div>
  `;
}

function setStaffOrdersFilter(status) {
  state.staffOrdersFilter = status;
  loadActiveTabContent();
}

function handleStaffOrdersSearch(val) {
  state.staffOrdersSearch = val || '';
  const listEl = document.getElementById('staff-orders-list');
  if (listEl) listEl.innerHTML = renderStaffOrdersListHtml();
}

function renderStaffOrdersListHtml() {
  const search = (state.staffOrdersSearch || '').trim().toLowerCase();
  const filtered = (state.staffOrders || []).filter(o => {
    const matchStatus = !state.staffOrdersFilter || o.status === state.staffOrdersFilter;
    const matchSearch = !search ||
      (o.order_number || '').toLowerCase().includes(search) ||
      (o.customer_name || '').toLowerCase().includes(search) ||
      (o.razorpay_payment_id || '').toLowerCase().includes(search);
    return matchStatus && matchSearch;
  });

  if (filtered.length === 0) {
    return `
      <div class="bg-white p-12 text-center rounded-2xl border border-zinc-200 shadow-sm">
        <p class="font-bold text-zinc-900 text-sm">No Online Orders Found</p>
        <p class="text-xs text-zinc-500 mt-1">Customer online orders placed from the storefront will appear here.</p>
      </div>
    `;
  }

  return `
    <div class="space-y-3">
      ${filtered.map(o => {
        const meta = ORDER_STATUS_META[o.status] || { label: o.status, badge: 'badge-info' };
        const isTerminal = o.status === 'completed' || o.status === 'cancelled';
        return `
          <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm">
            <div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-zinc-100 pb-3.5 mb-3.5">
              <div>
                <div class="flex flex-wrap items-center gap-2">
                  <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 border border-zinc-200">ID #${o.id}</span>
                  <span class="font-mono font-bold text-xs text-zinc-900">${escapeHtml(o.order_number)}</span>
                  ${renderOrderStatusBadge(o.status)}
                  <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                    o.stock_deducted ? 'bg-zinc-50 text-zinc-700 border-zinc-200' : 'bg-zinc-50 text-zinc-500 border-zinc-200'
                  }">
                    ${o.stock_deducted ? 'Stock Reserved / Deducted' : 'Stock Restored'}
                  </span>
                </div>
                <p class="text-xs text-zinc-600 mt-1.5">
                  Customer: <span class="font-semibold text-zinc-900">${escapeHtml(o.customer_name)}</span>
                  <span class="text-zinc-400 mx-1.5">•</span>
                  <span class="text-zinc-500">${escapeHtml((o.created_at || '').slice(0, 19).replace('T', ' '))}</span>
                  ${o.updated_by_name ? `<span class="text-zinc-400 mx-1.5">•</span><span class="text-zinc-500">Updated by ${escapeHtml(o.updated_by_name)}</span>` : ''}
                </p>
                <div class="mt-2 flex flex-wrap items-center gap-2">
                  <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-800 border border-zinc-200">
                    Method: ${escapeHtml(formatPaymentMethodLabel(o.payment_method))}
                  </span>
                  ${renderPaymentStatusBadge(o.payment_status, o.status)}
                  ${o.razorpay_payment_id ? `
                    <span class="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
                      TXN: ${escapeHtml(o.razorpay_payment_id)}
                    </span>
                  ` : ''}
                  ${o.razorpay_refund_id ? `
                    <span class="text-[10px] font-mono px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-700 border border-zinc-200">
                      Refund: ${escapeHtml(o.razorpay_refund_id)}
                    </span>
                  ` : ''}
                  ${o.payment_method === 'upi' && normalizePaymentStatus(o.payment_status, o.status) !== 'PAID' && o.status !== 'cancelled' ? `
                    <span class="text-[10px] font-medium text-amber-700">Awaiting verified UPI payment</span>
                  ` : ''}
                </div>
                <div class="mt-2 p-2.5 rounded-xl bg-zinc-50 border border-zinc-100">
                  <p class="text-[10px] font-bold uppercase tracking-wider text-zinc-400 mb-0.5">Delivery Address</p>
                  ${renderOrderAddressHtml(o)}
                </div>
                ${o.notes ? `<p class="text-[11px] text-zinc-500 mt-1.5">Note: "${escapeHtml(o.notes)}"</p>` : ''}
              </div>

              <div class="flex flex-wrap items-center gap-2">
                <div class="text-right mr-2">
                  <p class="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold">Order Total</p>
                  <p class="text-base font-bold text-zinc-900">₹${Number(o.total_amount).toFixed(2)}</p>
                </div>

                ${!isTerminal ? `
                  ${meta.next ? `
                    <button onclick="updateStaffOrderStatus(${o.id}, '${meta.next}')"
                      class="px-3 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
                      ${meta.nextLabel}
                    </button>
                  ` : ''}
                  <select id="order-status-select-${o.id}"
                    class="text-xs py-1.5 px-2.5 rounded-xl border border-zinc-200 bg-white font-medium text-zinc-800">
                    ${['pending', 'confirmed', 'processing', 'ready', 'completed'].map(st => `
                      <option value="${st}" ${o.status === st ? 'selected' : ''}>${ORDER_STATUS_META[st].label}</option>
                    `).join('')}
                  </select>
                  <button onclick="applySelectedOrderStatus(${o.id})"
                    class="px-2.5 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 font-semibold text-xs rounded-xl transition-colors">
                    Apply
                  </button>
                  <button onclick="confirmCancelCustomerOrder(${o.id}, '${escapeHtml(o.order_number)}')"
                    class="px-2.5 py-1.5 border border-rose-200 text-rose-700 hover:bg-rose-50 font-semibold text-xs rounded-xl transition-colors">
                    Cancel
                  </button>
                ` : `
                  <span class="text-xs text-zinc-400 font-medium px-2">
                    ${o.status === 'completed' ? 'Finalized & Recorded in Sales' : 'Order Cancelled'}
                  </span>
                `}
              </div>
            </div>

            <div class="overflow-x-auto">
              <table class="w-full text-left text-xs">
                <thead class="bg-zinc-50 text-zinc-500 uppercase font-semibold border-b border-zinc-100">
                  <tr>
                    <th class="py-2 px-3">Product</th>
                    <th class="py-2 px-3">SKU</th>
                    <th class="py-2 px-3 text-center">Qty</th>
                    <th class="py-2 px-3 text-right">Unit Price (₹)</th>
                    <th class="py-2 px-3 text-right">Subtotal (₹)</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-zinc-100">
                  ${(o.items || []).map(it => `
                    <tr>
                      <td class="py-2 px-3 font-semibold text-zinc-900">${escapeHtml(it.product_name)}</td>
                      <td class="py-2 px-3 font-mono text-[11px] text-zinc-500">${escapeHtml(it.sku)}</td>
                      <td class="py-2 px-3 text-center font-bold text-zinc-800">${it.quantity}</td>
                      <td class="py-2 px-3 text-right text-zinc-600">₹${Number(it.unit_price).toFixed(2)}</td>
                      <td class="py-2 px-3 text-right font-bold text-zinc-900">₹${Number(it.subtotal).toFixed(2)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

function applySelectedOrderStatus(orderId) {
  const sel = document.getElementById(`order-status-select-${orderId}`);
  if (!sel) return;
  updateStaffOrderStatus(orderId, sel.value);
}

function confirmCancelCustomerOrder(orderId, orderNumber) {
  openModal(`
    <div class="p-6 text-center">
      <h3 class="font-bold text-base text-zinc-900 mb-1">Cancel Customer Order</h3>
      <p class="text-xs text-zinc-600 mb-5">
        Cancel order <span class="font-mono font-bold text-zinc-900">${escapeHtml(orderNumber)}</span>?
        Any previously deducted product stock will be automatically restored to inventory.
      </p>
      <div class="flex justify-center gap-2">
        <button onclick="closeModal()" class="px-3.5 py-1.5 border border-zinc-200 rounded-xl text-zinc-600 hover:bg-zinc-50 text-xs">Keep Order</button>
        <button onclick="closeModal(); updateStaffOrderStatus(${orderId}, 'cancelled')"
          class="px-4 py-1.5 bg-rose-600 hover:bg-rose-700 text-white font-semibold rounded-xl text-xs">Confirm Cancel</button>
      </div>
    </div>
  `);
}

async function updateStaffOrderStatus(orderId, newStatus) {
  try {
    const res = await api(`/orders/${orderId}/status`, 'PUT', { status: newStatus });
    showToast('success', res.message || `Order updated to ${newStatus}`);
    renderApp();
  } catch (err) {
    showToast('error', err.message || 'Could not update order status');
  }
}

// =========================================================================
// MODULE 13: CUSTOMER-FACING ONLINE SHOP, CART, CHECKOUT & ORDER TRACKING
// =========================================================================

async function renderCustomerStoreView(root) {
  const cartQtyCount = state.cart.reduce((sum, item) => sum + item.quantity, 0);
  const custSignedIn = isCustomerAuthenticated();
  const custFirstName = custSignedIn ? (state.customerUser.full_name || 'Account').split(/\s+/)[0] : '';

  root.innerHTML = `
    <div id="toast-container" class="fixed top-20 right-5 z-50 flex flex-col gap-2"></div>
    <div id="modal-container" class="hidden"></div>

    <div class="min-h-screen bg-[#FAFAFA] text-zinc-900 flex flex-col font-sans">
      <!-- Clean White Storefront Header -->
      <header class="bg-white border-b border-zinc-200 sticky top-0 z-30 shadow-xs">
        <div class="max-w-7xl mx-auto px-3 sm:px-6 py-2.5 flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2 cursor-pointer flex-shrink-0" onclick="enterCustomerStore('catalog')">
            <div class="w-8 h-8 rounded-lg bg-zinc-900 flex items-center justify-center text-white font-bold text-sm shadow-xs">
              Q
            </div>
            <div>
              <span class="font-bold text-zinc-900 text-base tracking-tight">Quickstock</span>
              <span class="hidden sm:inline-block ml-1.5 text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                Online Shop
              </span>
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-end gap-1.5 sm:gap-2">
            <div class="flex p-1 bg-zinc-100 rounded-xl text-xs font-semibold">
              <button onclick="switchStoreTab('catalog')"
                class="px-2.5 sm:px-3 py-1.5 rounded-lg transition-all whitespace-nowrap ${state.storeTab === 'catalog' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-500 hover:text-zinc-900'}">
                Shop Products
              </button>
              <button onclick="switchStoreTab('orders')"
                class="px-2.5 sm:px-3 py-1.5 rounded-lg transition-all whitespace-nowrap flex items-center gap-1.5 ${state.storeTab === 'orders' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-500 hover:text-zinc-900'}">
                <span>My Orders</span>
                <span id="my-orders-count-badge" class="${getCombinedCustomerOrdersBadgeCount() > 0 ? '' : 'hidden '}text-[10px] px-1.5 py-0.2 rounded-full bg-zinc-900 text-white font-bold">${getCombinedCustomerOrdersBadgeCount()}</span>
              </button>
            </div>

            ${state.storeTab === 'catalog' ? `
              <button onclick="scrollToCart()"
                class="lg:hidden relative px-2.5 py-1.5 bg-zinc-900 text-white rounded-xl text-xs font-semibold flex items-center gap-1 whitespace-nowrap">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 3h2l.4 2M7 13h10l4-8H5.4M7 13L5.4 5M7 13l-2.293 2.293c-.63.63-.184 1.707.707 1.707H17m0 0a2 2 0 100 4 2 2 0 000-4zm-8 2a2 2 0 11-4 0 2 2 0 014 0z"/></svg>
                <span id="mobile-cart-badge">${cartQtyCount}</span>
              </button>
            ` : ''}

            ${custSignedIn ? `
              <button onclick="switchStoreTab('profile')"
                class="px-2.5 sm:px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors whitespace-nowrap flex items-center gap-1.5 ${state.storeTab === 'profile' ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-white hover:bg-zinc-50 text-zinc-800 border-zinc-200'}">
                <span class="w-4 h-4 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold flex items-center justify-center">${escapeHtml(custFirstName.charAt(0).toUpperCase())}</span>
                <span>${escapeHtml(custFirstName)}</span>
              </button>
              <button onclick="handleCustomerLogout()"
                class="px-2.5 sm:px-3 py-1.5 bg-white hover:bg-zinc-50 text-zinc-600 hover:text-rose-700 border border-zinc-200 rounded-xl text-xs font-semibold transition-colors whitespace-nowrap">
                Sign Out
              </button>
            ` : `
              <button onclick="switchStoreTab('account')"
                class="px-2.5 sm:px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors whitespace-nowrap ${state.storeTab === 'account' ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-white hover:bg-zinc-50 text-zinc-800 border-zinc-200'}">
                <span class="hidden sm:inline">Sign In / Create Account</span>
                <span class="sm:hidden">Sign In</span>
              </button>
            `}
          </div>
        </div>
      </header>

      <main class="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6" id="store-main-content">
        <div class="text-center py-12">
          <div class="w-8 h-8 border-2 border-zinc-900 border-t-transparent rounded-full animate-spin mx-auto mb-2.5"></div>
          <p class="text-zinc-500 text-xs">Loading...</p>
        </div>
      </main>

      <footer class="border-t border-zinc-200 bg-white mt-8">
        <div class="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-col sm:flex-row items-center justify-between gap-2 text-[11px] text-zinc-500">
          <span>Quickstock Online Shop — Daily Essentials Delivered</span>
          <div class="flex items-center gap-4">
            <button type="button" onclick="switchStoreTab('catalog')" class="hover:text-zinc-900 font-medium">Shop Products</button>
            <button type="button" onclick="switchStoreTab('orders')" class="hover:text-zinc-900 font-medium">My Orders</button>
            ${custSignedIn
              ? `<button type="button" onclick="switchStoreTab('profile')" class="hover:text-zinc-900 font-medium">My Profile</button>
                 <button type="button" onclick="handleCustomerLogout()" class="hover:text-rose-700 font-medium">Sign Out</button>`
              : `<button type="button" onclick="switchStoreTab('account')" class="hover:text-zinc-900 font-medium">Sign In / Create Account</button>`}
          </div>
        </div>
      </footer>
    </div>
  `;

  if (state.storeTab === 'account') {
    if (isCustomerAuthenticated()) {
      state.storeTab = 'profile';
      await renderCustomerProfileView();
    } else {
      await loadOtpConfig();
      renderCustomerAccountView();
    }
  } else if (state.storeTab === 'profile') {
    await renderCustomerProfileView();
  } else if (state.storeTab === 'orders') {
    await loadAndRenderCustomerOrders();
  } else {
    await loadAndRenderStoreCatalog();
  }
}

function switchStoreTab(tab) {
  state.storeTab = tab;
  renderApp();
}

function scrollToCart() {
  const el = document.getElementById('customer-cart-panel');
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function loadAndRenderStoreCatalog() {
  const main = document.getElementById('store-main-content');
  if (!main) return;

  state.storeLoading = true;
  state.storeError = null;

  try {
    const [prodRes, catRes, payRes, myOrdRes] = await Promise.all([
      apiStore('/store/products'),
      apiStore('/store/categories'),
      apiStore('/store/payment-config').catch(() => ({ gateway: 'razorpay', upi_configured: false, mode: 'unconfigured', key_id: '' })),
      isCustomerAuthenticated() ? apiStore('/store/orders/my').catch(() => null) : Promise.resolve(null)
    ]);
    state.storeProducts = prodRes.products || [];
    state.storeCategories = catRes.categories || [];
    if (myOrdRes && Array.isArray(myOrdRes.orders)) {
      state.customerAccountOrderNumbers = myOrdRes.orders.map(o => o.order_number);
    }
    state.storePaymentConfig = {
      gateway: payRes.gateway || 'razorpay',
      upi_configured: Boolean(payRes.upi_configured),
      webhook_configured: Boolean(payRes.webhook_configured),
      mode: payRes.mode || 'unconfigured',
      key_id: payRes.key_id || '',
      supported_upi_flows: payRes.supported_upi_flows || ['intent', 'qr']
    };
    reconcileCartWithLiveStock();
  } catch (err) {
    state.storeError = err.message || 'Unable to load products right now.';
  } finally {
    state.storeLoading = false;
  }

  if (state.storeError) {
    main.innerHTML = `
      <div class="p-6 bg-rose-50 border border-rose-200 rounded-2xl text-rose-800 text-xs max-w-xl mx-auto text-center">
        <h3 class="font-bold text-sm mb-1">Could Not Load Catalogue</h3>
        <p class="mb-3">${escapeHtml(state.storeError)}</p>
        <button onclick="loadAndRenderStoreCatalog()" class="px-4 py-2 bg-zinc-900 text-white rounded-xl font-semibold">Retry</button>
      </div>
    `;
    return;
  }

  main.innerHTML = `
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <!-- Left: Product Catalogue -->
      <div class="lg:col-span-8 space-y-5">
        <div class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm space-y-3">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h1 class="text-base font-bold text-zinc-900">Available Shop Products</h1>
              <p class="text-xs text-zinc-500">Fresh daily essentials currently in stock and ready to order</p>
            </div>
            <div class="relative sm:w-64">
              <svg class="w-4 h-4 text-zinc-400 absolute left-3 top-2.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
              <input type="text" id="store-search-input" value="${escapeHtml(state.storeSearch)}"
                oninput="handleStoreSearch(this.value)"
                placeholder="Search products..."
                class="w-full pl-9 pr-3 py-1.5 text-xs rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-1.5 pt-1" id="store-category-pills">
            ${renderStoreCategoryPillsHtml()}
          </div>
        </div>

        <div id="store-catalog-grid">
          ${renderStoreCatalogGridHtml()}
        </div>
      </div>

      <!-- Right: Shopping Cart & Checkout -->
      <div class="lg:col-span-4 lg:sticky lg:top-20" id="customer-cart-panel">
        ${renderStoreCartPanelHtml()}
      </div>
    </div>
  `;
}

function reconcileCartWithLiveStock() {
  if (!state.cart.length) return;
  const prodMap = new Map(state.storeProducts.map(p => [p.id, p]));
  let adjusted = false;
  const nextCart = [];

  for (const item of state.cart) {
    const live = prodMap.get(item.product_id);
    if (!live || live.current_stock <= 0) {
      adjusted = true;
      continue;
    }
    const clampedQty = Math.min(item.quantity, live.current_stock);
    if (clampedQty !== item.quantity) adjusted = true;
    nextCart.push({
      product_id: live.id,
      name: live.name,
      sku: live.sku,
      unit_price: Number(live.selling_price),
      quantity: clampedQty
    });
  }

  if (adjusted) {
    state.cart = nextCart;
    saveCart();
    state.checkoutError = 'Some cart item quantities were adjusted to match updated shop stock.';
  }
}

function renderStoreCategoryPillsHtml() {
  return `
    <button onclick="setStoreCategory('')"
      class="px-3 py-1 rounded-full text-xs font-semibold border transition-colors ${!state.storeCategory ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-white text-zinc-600 border-zinc-200 hover:bg-zinc-50'}">
      All Items
    </button>
    ${state.storeCategories.map(c => `
      <button onclick="setStoreCategory('${c.id}')"
        class="px-3 py-1 rounded-full text-xs font-semibold border transition-colors ${String(state.storeCategory) === String(c.id) ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-white text-zinc-600 border-zinc-200 hover:bg-zinc-50'}">
        ${escapeHtml(c.name)}
      </button>
    `).join('')}
  `;
}

function setStoreCategory(catId) {
  state.storeCategory = catId;
  const pillsEl = document.getElementById('store-category-pills');
  const gridEl = document.getElementById('store-catalog-grid');
  if (pillsEl) pillsEl.innerHTML = renderStoreCategoryPillsHtml();
  if (gridEl) gridEl.innerHTML = renderStoreCatalogGridHtml();
}

function handleStoreSearch(val) {
  state.storeSearch = val || '';
  const gridEl = document.getElementById('store-catalog-grid');
  if (gridEl) gridEl.innerHTML = renderStoreCatalogGridHtml();
}

function renderStoreCatalogGridHtml() {
  const search = (state.storeSearch || '').trim().toLowerCase();
  const filtered = state.storeProducts.filter(p => {
    if (p.current_stock <= 0) return false;
    const matchCat = !state.storeCategory || String(p.category_id) === String(state.storeCategory);
    const matchSearch = !search ||
      (p.name || '').toLowerCase().includes(search) ||
      (p.sku || '').toLowerCase().includes(search) ||
      (p.description || '').toLowerCase().includes(search);
    return matchCat && matchSearch;
  });

  if (filtered.length === 0) {
    return `
      <div class="bg-white p-12 text-center rounded-2xl border border-zinc-200 shadow-sm">
        <p class="font-bold text-zinc-900 text-sm">No Available Products Found</p>
        <p class="text-xs text-zinc-500 mt-1">Try clearing your search or selecting a different category.</p>
      </div>
    `;
  }

  return `
    <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
      ${filtered.map(p => {
        const cartItem = state.cart.find(c => c.product_id === p.id);
        const inCartQty = cartItem ? cartItem.quantity : 0;
        const isLow = p.stock_status === 'Low Stock';
        const atMaxStock = inCartQty >= p.current_stock;
        const initials = (p.name || 'P').slice(0, 2).toUpperCase();

        return `
          <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col justify-between gap-4 hover:border-zinc-300 transition-colors">
            <div>
              <div class="flex items-start gap-3.5">
                ${p.image_url ? `
                  <img src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.name)}" class="w-14 h-14 rounded-xl object-cover border border-zinc-200 flex-shrink-0">
                ` : `
                  <div class="w-12 h-12 rounded-xl bg-zinc-100 border border-zinc-200 flex items-center justify-center font-bold text-xs text-zinc-700 flex-shrink-0">
                    ${escapeHtml(initials)}
                  </div>
                `}
                <div class="min-w-0 flex-1">
                  <div class="flex items-center justify-between gap-2">
                    <span class="text-[10px] font-semibold uppercase tracking-wider text-zinc-500 truncate">${escapeHtml(p.category_name || 'Shop Item')}</span>
                  </div>
                  <h3 class="font-bold text-sm text-zinc-900 leading-snug mt-0.5">${escapeHtml(p.name)}</h3>
                  ${p.description ? `<p class="text-xs text-zinc-500 mt-1 line-clamp-2">${escapeHtml(p.description)}</p>` : ''}
                </div>
              </div>
            </div>

            <div class="pt-3 border-t border-zinc-100 flex items-center justify-between gap-3">
              <div>
                <p class="text-base font-bold text-zinc-900">₹${Number(p.selling_price).toFixed(2)}</p>
                <span class="inline-block mt-0.5 text-[10px] font-semibold px-2 py-0.5 rounded-full ${isLow ? 'badge-warning' : 'badge-success'}">
                  ${isLow ? `Only ${p.current_stock} left` : `${p.current_stock} in stock`}
                </span>
              </div>

              ${inCartQty > 0 ? `
                <div class="flex items-center gap-1.5">
                  <button onclick="updateCartItemQty(${p.id}, -1)"
                    class="w-7 h-7 rounded-lg border border-zinc-200 bg-white hover:bg-zinc-100 text-zinc-800 font-bold text-xs flex items-center justify-center">
                    −
                  </button>
                  <span class="w-7 text-center text-xs font-bold text-zinc-900">${inCartQty}</span>
                  <button onclick="updateCartItemQty(${p.id}, 1)" ${atMaxStock ? 'disabled' : ''}
                    class="w-7 h-7 rounded-lg border border-zinc-200 bg-white hover:bg-zinc-100 disabled:opacity-40 text-zinc-800 font-bold text-xs flex items-center justify-center"
                    title="${atMaxStock ? 'Maximum available stock reached' : 'Add one more'}">
                    +
                  </button>
                </div>
              ` : `
                <button onclick="addToStoreCart(${p.id})"
                  class="px-3.5 py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
                  + Add to Cart
                </button>
              `}
            </div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

function renderStoreCartPanelHtml() {
  prefillCheckoutFromCustomerProfile(false);
  const custSignedIn = isCustomerAuthenticated();
  const prodMap = new Map(state.storeProducts.map(p => [p.id, p]));
  const subtotal = state.cart.reduce((sum, it) => sum + (it.unit_price * it.quantity), 0);
  const totalQty = state.cart.reduce((sum, it) => sum + it.quantity, 0);

  return `
    <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm space-y-4">
      <div class="flex items-center justify-between border-b border-zinc-100 pb-3">
        <div>
          <h2 class="font-bold text-sm text-zinc-900">Your Cart (${totalQty})</h2>
          <p class="text-[11px] text-zinc-500">Review items and submit your order</p>
        </div>
        ${state.cart.length > 0 ? `
          <button onclick="clearStoreCart()" class="text-[11px] text-zinc-500 hover:text-rose-600 font-semibold">Clear</button>
        ` : ''}
      </div>

      ${state.lastOrderConfirmation && state.cart.length === 0 ? (() => {
        const conf = state.lastOrderConfirmation;
        const confPmStatus = normalizePaymentStatus(conf.payment_status, conf.status);
        const isConfirmedPaidOrCod = conf.payment_method !== 'upi' || confPmStatus === 'PAID';
        const isFailedConf = conf.payment_method === 'upi' && confPmStatus === 'FAILED';
        const boxCls = isFailedConf
          ? 'bg-rose-50/70 border-rose-200 text-rose-900'
          : isConfirmedPaidOrCod
            ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
            : 'bg-zinc-50 border-zinc-200 text-zinc-900';
        const titleCls = isFailedConf ? 'text-rose-800' : isConfirmedPaidOrCod ? 'text-emerald-800' : 'text-zinc-800';
        const titleTxt = conf.payment_method === 'upi'
          ? (confPmStatus === 'PAID' ? 'Order & UPI Payment Confirmed' : confPmStatus === 'FAILED' ? 'Order Created — Payment Failed' : 'Order Created — Complete UPI Payment')
          : 'Order Confirmed';
        return `
        <div class="p-4 rounded-2xl border ${boxCls} space-y-2.5">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold uppercase tracking-wide ${titleCls}">${titleTxt}</span>
            ${renderOrderStatusBadge(conf.status)}
          </div>
          <p class="text-xs">
            Order <span class="font-mono font-bold">${escapeHtml(conf.order_number)}</span> has been placed for <span class="font-semibold">${escapeHtml(conf.customer_name)}</span>.
          </p>
          <div class="bg-white/90 rounded-xl p-2.5 border border-zinc-200/80 text-[11px] space-y-1.5">
            <div class="flex justify-between">
              <span class="text-zinc-500">Order Total:</span>
              <span class="font-bold text-zinc-900">₹${Number(conf.total_amount).toFixed(2)}</span>
            </div>
            <div class="flex justify-between">
              <span class="text-zinc-500">Payment Method:</span>
              <span class="font-semibold text-zinc-900">${escapeHtml(formatPaymentMethodLabel(conf.payment_method))}</span>
            </div>
            <div class="flex justify-between items-center">
              <span class="text-zinc-500">Payment Status:</span>
              ${renderPaymentStatusBadge(conf.payment_status, conf.status)}
            </div>
            ${conf.razorpay_payment_id ? `
              <div class="flex justify-between">
                <span class="text-zinc-500">Transaction ID:</span>
                <span class="font-mono font-semibold text-zinc-900">${escapeHtml(conf.razorpay_payment_id)}</span>
              </div>
            ` : ''}
            <div class="flex justify-between">
              <span class="text-zinc-500">Tracking Code:</span>
              <span class="font-mono font-semibold text-zinc-800">${escapeHtml(getOrderTrackingToken(conf.order_number, conf.tracking_token || ''))}</span>
            </div>
            <div class="pt-1 border-t border-zinc-100">
              <span class="text-zinc-500 block text-[10px] font-semibold uppercase">Deliver To</span>
              ${renderOrderAddressHtml(conf)}
            </div>
          </div>
          ${conf.payment_method === 'upi' ? renderUpiNextStepHtml(state.lastOrderPaymentInfo || state.storePaymentConfig, conf.total_amount, conf) : ''}
          <button onclick="switchStoreTab('orders')"
            class="w-full py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
            Track Order Status →
          </button>
        </div>
      `;
      })() : ''}

      ${state.cart.length === 0 ? `
        <div class="py-8 text-center border border-dashed border-zinc-200 rounded-2xl">
          <p class="text-xs font-semibold text-zinc-700">Your cart is empty</p>
          <p class="text-[11px] text-zinc-400 mt-1">Add products from the shop catalogue to place an order.</p>
        </div>
      ` : `
        <div class="space-y-2.5 max-h-64 overflow-y-auto pr-1">
          ${state.cart.map(it => {
            const live = prodMap.get(it.product_id);
            const maxStock = live ? live.current_stock : it.quantity;
            const lineTotal = it.unit_price * it.quantity;
            return `
              <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200/80 flex items-center justify-between gap-2">
                <div class="min-w-0 flex-1">
                  <p class="text-xs font-semibold text-zinc-900 truncate">${escapeHtml(it.name)}</p>
                  <p class="text-[11px] text-zinc-500">₹${Number(it.unit_price).toFixed(2)} each · ${maxStock} available</p>
                </div>
                <div class="flex items-center gap-1.5">
                  <button onclick="updateCartItemQty(${it.product_id}, -1)"
                    class="w-6 h-6 rounded-md border border-zinc-200 bg-white hover:bg-zinc-100 text-xs font-bold">−</button>
                  <span class="w-5 text-center text-xs font-bold">${it.quantity}</span>
                  <button onclick="updateCartItemQty(${it.product_id}, 1)" ${it.quantity >= maxStock ? 'disabled' : ''}
                    class="w-6 h-6 rounded-md border border-zinc-200 bg-white hover:bg-zinc-100 disabled:opacity-40 text-xs font-bold">+</button>
                </div>
                <div class="text-right ml-1">
                  <p class="text-xs font-bold text-zinc-900">₹${lineTotal.toFixed(2)}</p>
                  <button onclick="removeFromStoreCart(${it.product_id})" class="text-[10px] text-zinc-400 hover:text-rose-600">Remove</button>
                </div>
              </div>
            `;
          }).join('')}
        </div>

        <div class="border-t border-zinc-100 pt-3 space-y-1.5 text-xs">
          <div class="flex justify-between text-zinc-600">
            <span>Subtotal</span>
            <span class="font-semibold text-zinc-900">₹${subtotal.toFixed(2)}</span>
          </div>
          <div class="flex justify-between text-sm font-bold text-zinc-900 pt-1 border-t border-zinc-100">
            <span>Order Total</span>
            <span>₹${subtotal.toFixed(2)}</span>
          </div>
        </div>

        ${state.checkoutError ? `
          <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
            ${escapeHtml(state.checkoutError)}
          </div>
        ` : ''}

        <form onsubmit="submitCustomerOrder(event)" novalidate class="space-y-3.5 pt-1">
          <!-- Customer Account / Guest Banner -->
          ${custSignedIn ? `
            <div class="p-3 rounded-xl bg-emerald-50/70 border border-emerald-200 text-xs flex items-center justify-between gap-2">
              <div class="min-w-0">
                <p class="font-semibold text-emerald-950 truncate">Signed in as ${escapeHtml(state.customerUser.full_name)}</p>
                <p class="text-[11px] text-emerald-800 truncate">${escapeHtml(state.customerUser.email)}</p>
              </div>
              <button type="button" onclick="switchStoreTab('profile')" class="text-[11px] font-semibold text-emerald-900 hover:underline whitespace-nowrap">
                Edit Profile
              </button>
            </div>
          ` : `
            <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs flex items-center justify-between gap-2">
              <div>
                <p class="font-semibold text-zinc-900">Checking out as Guest</p>
                <p class="text-[11px] text-zinc-500">Sign in to prefill your saved address & view order history</p>
              </div>
              <button type="button" onclick="switchStoreTab('account')" class="px-2.5 py-1 bg-white hover:bg-zinc-100 border border-zinc-200 rounded-lg text-[11px] font-semibold text-zinc-900 whitespace-nowrap">
                Sign In
              </button>
            </div>
          `}

          <!-- Delivery Address Section -->
          <div class="p-3.5 rounded-xl bg-zinc-50 border border-zinc-200/80 space-y-2.5">
            <div class="flex items-center justify-between gap-2">
              <p class="text-[11px] font-bold uppercase tracking-wider text-zinc-700">Delivery Address</p>
              ${custSignedIn ? `
                <button type="button" onclick="prefillCheckoutFromCustomerProfile(true); refreshCartAndCatalogUI();"
                  class="text-[11px] font-semibold text-zinc-600 hover:text-zinc-900">
                  Reset to saved
                </button>
              ` : ''}
            </div>

            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Full Name *</label>
              <input type="text" id="co-customer-name" required minlength="2" maxlength="100"
                value="${escapeHtml(state.checkoutForm.customer_name)}"
                oninput="updateCheckoutField('customer_name', this.value)"
                placeholder="Enter your full name"
                class="w-full text-xs py-2 px-3 rounded-xl border bg-white ${state.checkoutFieldErrors.customer_name ? 'border-rose-400' : 'border-zinc-200'} focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
              ${state.checkoutFieldErrors.customer_name ? `<p class="text-[11px] text-rose-600 mt-1">${escapeHtml(state.checkoutFieldErrors.customer_name)}</p>` : ''}
            </div>

            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Phone Number (India) *</label>
              <input type="tel" id="co-customer-phone" required maxlength="15"
                value="${escapeHtml(state.checkoutForm.customer_phone)}"
                oninput="updateCheckoutField('customer_phone', this.value)"
                placeholder="10-digit mobile (e.g. 9876543210)"
                class="w-full text-xs py-2 px-3 rounded-xl border bg-white ${state.checkoutFieldErrors.customer_phone ? 'border-rose-400' : 'border-zinc-200'} focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
              ${state.checkoutFieldErrors.customer_phone ? `<p class="text-[11px] text-rose-600 mt-1">${escapeHtml(state.checkoutFieldErrors.customer_phone)}</p>` : ''}
            </div>

            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Street / House No. & Locality *</label>
              <input type="text" id="co-delivery-street" required minlength="5" maxlength="200"
                value="${escapeHtml(state.checkoutForm.delivery_street)}"
                oninput="updateCheckoutField('delivery_street', this.value)"
                placeholder="House/Flat No., Building, Street, Area"
                class="w-full text-xs py-2 px-3 rounded-xl border bg-white ${state.checkoutFieldErrors.delivery_street ? 'border-rose-400' : 'border-zinc-200'} focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
              ${state.checkoutFieldErrors.delivery_street ? `<p class="text-[11px] text-rose-600 mt-1">${escapeHtml(state.checkoutFieldErrors.delivery_street)}</p>` : ''}
            </div>

            <div class="grid grid-cols-2 gap-2">
              <div>
                <label class="block text-xs font-semibold text-zinc-700 mb-1">City *</label>
                <input type="text" id="co-delivery-city" required minlength="2" maxlength="80"
                  value="${escapeHtml(state.checkoutForm.delivery_city)}"
                  oninput="updateCheckoutField('delivery_city', this.value)"
                  placeholder="e.g. Mumbai"
                  class="w-full text-xs py-2 px-3 rounded-xl border bg-white ${state.checkoutFieldErrors.delivery_city ? 'border-rose-400' : 'border-zinc-200'} focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
                ${state.checkoutFieldErrors.delivery_city ? `<p class="text-[11px] text-rose-600 mt-1">${escapeHtml(state.checkoutFieldErrors.delivery_city)}</p>` : ''}
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-700 mb-1">State *</label>
                <input type="text" id="co-delivery-state" required minlength="2" maxlength="80"
                  value="${escapeHtml(state.checkoutForm.delivery_state)}"
                  oninput="updateCheckoutField('delivery_state', this.value)"
                  placeholder="e.g. Maharashtra"
                  class="w-full text-xs py-2 px-3 rounded-xl border bg-white ${state.checkoutFieldErrors.delivery_state ? 'border-rose-400' : 'border-zinc-200'} focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
                ${state.checkoutFieldErrors.delivery_state ? `<p class="text-[11px] text-rose-600 mt-1">${escapeHtml(state.checkoutFieldErrors.delivery_state)}</p>` : ''}
              </div>
            </div>

            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">PIN Code *</label>
              <input type="text" id="co-delivery-pin" required maxlength="6" inputmode="numeric"
                value="${escapeHtml(state.checkoutForm.delivery_pin_code)}"
                oninput="updateCheckoutField('delivery_pin_code', this.value)"
                placeholder="6-digit PIN code (e.g. 400001)"
                class="w-full text-xs py-2 px-3 rounded-xl border bg-white font-mono ${state.checkoutFieldErrors.delivery_pin_code ? 'border-rose-400' : 'border-zinc-200'} focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
              ${state.checkoutFieldErrors.delivery_pin_code ? `<p class="text-[11px] text-rose-600 mt-1">${escapeHtml(state.checkoutFieldErrors.delivery_pin_code)}</p>` : ''}
            </div>

            ${custSignedIn ? `
              <label class="flex items-center gap-2 pt-1 cursor-pointer text-[11px] text-zinc-700">
                <input type="checkbox" id="co-save-to-profile"
                  ${state.checkoutForm.save_to_profile !== false ? 'checked' : ''}
                  onchange="state.checkoutForm.save_to_profile = this.checked"
                  class="accent-zinc-900 rounded">
                <span>Save these contact & delivery details to my customer profile</span>
              </label>
            ` : ''}
          </div>

          <!-- Payment Method Section -->
          <div class="p-3.5 rounded-xl bg-zinc-50 border border-zinc-200/80 space-y-2">
            <p class="text-[11px] font-bold uppercase tracking-wider text-zinc-700">Payment Method *</p>

            <label class="flex items-start gap-2.5 p-2.5 rounded-xl border bg-white cursor-pointer transition-colors ${state.checkoutForm.payment_method === 'cod' ? 'border-zinc-900 ring-1 ring-zinc-900' : 'border-zinc-200 hover:border-zinc-300'}">
              <input type="radio" name="co-payment-method" value="cod"
                ${state.checkoutForm.payment_method === 'cod' ? 'checked' : ''}
                onchange="selectPaymentMethod('cod')"
                class="mt-0.5 accent-zinc-900">
              <div class="text-xs">
                <span class="font-semibold text-zinc-900 block">Cash on Delivery (COD)</span>
                <span class="text-[11px] text-zinc-500">Pay ₹${subtotal.toFixed(2)} in cash when your order arrives</span>
              </div>
            </label>

            <label class="flex items-start gap-2.5 p-2.5 rounded-xl border bg-white cursor-pointer transition-colors ${state.checkoutForm.payment_method === 'upi' ? 'border-zinc-900 ring-1 ring-zinc-900' : 'border-zinc-200 hover:border-zinc-300'}">
              <input type="radio" name="co-payment-method" value="upi"
                ${state.checkoutForm.payment_method === 'upi' ? 'checked' : ''}
                onchange="selectPaymentMethod('upi')"
                class="mt-0.5 accent-zinc-900">
              <div class="text-xs">
                <span class="font-semibold text-zinc-900 block">UPI (Razorpay Checkout)</span>
                <span class="text-[11px] text-zinc-500">Pay ₹${subtotal.toFixed(2)} instantly via UPI Apps (Intent) or UPI QR</span>
              </div>
            </label>

            ${state.checkoutFieldErrors.payment_method ? `<p class="text-[11px] text-rose-600">${escapeHtml(state.checkoutFieldErrors.payment_method)}</p>` : ''}

            ${state.checkoutForm.payment_method === 'upi' ? `
              <div class="pt-1">
                ${renderUpiNextStepHtml(state.storePaymentConfig, subtotal, false)}
              </div>
            ` : ''}
          </div>

          <div>
            <label class="block text-xs font-semibold text-zinc-700 mb-1">Order Notes (Optional)</label>
            <textarea id="co-order-notes" rows="2" maxlength="500"
              oninput="updateCheckoutField('notes', this.value)"
              placeholder="Delivery landmark or pickup instructions..."
              class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">${escapeHtml(state.checkoutForm.notes)}</textarea>
          </div>
          <button type="submit" id="btn-place-online-order" ${state.submittingOrder ? 'disabled' : ''}
            class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-bold text-xs rounded-xl shadow-sm transition-all flex items-center justify-center gap-2">
            ${state.submittingOrder ? `
              <span class="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin"></span>
              <span>${state.checkoutForm.payment_method === 'upi' ? 'Preparing UPI Checkout...' : 'Placing Order...'}</span>
            ` : `
              <span>${state.checkoutForm.payment_method === 'upi' ? `Pay ₹${subtotal.toFixed(2)} via UPI` : `Place Order (₹${subtotal.toFixed(2)})`}</span>
            `}
          </button>
        </form>
      `}
    </div>
  `;
}

function refreshCartAndCatalogUI() {
  const gridEl = document.getElementById('store-catalog-grid');
  const cartEl = document.getElementById('customer-cart-panel');
  const badgeEl = document.getElementById('mobile-cart-badge');
  const ordersBadgeEl = document.getElementById('my-orders-count-badge');
  if (gridEl) gridEl.innerHTML = renderStoreCatalogGridHtml();
  if (cartEl) cartEl.innerHTML = renderStoreCartPanelHtml();
  if (badgeEl) badgeEl.textContent = String(state.cart.reduce((sum, i) => sum + i.quantity, 0));
  if (ordersBadgeEl) {
    const cnt = getCombinedCustomerOrdersBadgeCount();
    ordersBadgeEl.textContent = String(cnt);
    ordersBadgeEl.classList.toggle('hidden', cnt === 0);
  }
}

function addToStoreCart(prodId) {
  const prod = state.storeProducts.find(p => p.id === prodId);
  if (!prod || prod.current_stock <= 0) {
    showToast('error', 'This product is currently unavailable.');
    return;
  }
  const existing = state.cart.find(c => c.product_id === prodId);
  const nextQty = (existing ? existing.quantity : 0) + 1;
  if (nextQty > prod.current_stock) {
    showToast('warning', `Only ${prod.current_stock} unit(s) of ${prod.name} available.`);
    return;
  }

  if (existing) {
    existing.quantity = nextQty;
    existing.unit_price = Number(prod.selling_price);
  } else {
    state.cart.push({
      product_id: prod.id,
      name: prod.name,
      sku: prod.sku,
      unit_price: Number(prod.selling_price),
      quantity: 1
    });
  }

  state.lastOrderConfirmation = null;
  state.checkoutError = null;
  saveCart();
  refreshCartAndCatalogUI();
}

function updateCartItemQty(prodId, delta) {
  const idx = state.cart.findIndex(c => c.product_id === prodId);
  if (idx === -1) return;

  const prod = state.storeProducts.find(p => p.id === prodId);
  const maxStock = prod ? prod.current_stock : state.cart[idx].quantity;
  const nextQty = state.cart[idx].quantity + delta;

  if (nextQty <= 0) {
    state.cart.splice(idx, 1);
  } else if (nextQty > maxStock) {
    showToast('warning', `Only ${maxStock} unit(s) available in stock.`);
    return;
  } else {
    state.cart[idx].quantity = nextQty;
  }

  state.checkoutError = null;
  saveCart();
  refreshCartAndCatalogUI();
}

function removeFromStoreCart(prodId) {
  state.cart = state.cart.filter(c => c.product_id !== prodId);
  state.checkoutError = null;
  saveCart();
  refreshCartAndCatalogUI();
}

function clearStoreCart() {
  state.cart = [];
  state.checkoutError = null;
  saveCart();
  refreshCartAndCatalogUI();
}

function updateCheckoutField(field, value) {
  state.checkoutForm[field] = value;
  if (state.checkoutFieldErrors[field]) {
    delete state.checkoutFieldErrors[field];
  }
}

function selectPaymentMethod(method) {
  state.checkoutForm.payment_method = method;
  if (state.checkoutFieldErrors.payment_method) {
    delete state.checkoutFieldErrors.payment_method;
  }
  state.checkoutError = null;
  const cartEl = document.getElementById('customer-cart-panel');
  if (cartEl) cartEl.innerHTML = renderStoreCartPanelHtml();
}

function normalizeIndianPhoneClient(raw) {
  let cleaned = String(raw || '').trim().replace(/[\s\-()]+/g, '');
  if (cleaned.startsWith('+91')) cleaned = cleaned.slice(3);
  else if (cleaned.startsWith('91') && cleaned.length === 12) cleaned = cleaned.slice(2);
  else if (cleaned.startsWith('0') && cleaned.length === 11) cleaned = cleaned.slice(1);
  return /^[6-9]\d{9}$/.test(cleaned) ? cleaned : null;
}

function validateCheckoutForm() {
  const f = state.checkoutForm;
  const errors = {};
  const name = (f.customer_name || '').trim();
  const phone = normalizeIndianPhoneClient(f.customer_phone);
  const street = (f.delivery_street || '').trim();
  const city = (f.delivery_city || '').trim();
  const st = (f.delivery_state || '').trim();
  const pin = (f.delivery_pin_code || '').trim();
  const pm = (f.payment_method || '').trim().toLowerCase();

  if (name.length < 2 || name.length > 100) {
    errors.customer_name = 'Enter full name (2–100 characters).';
  }
  if (!phone) {
    errors.customer_phone = 'Enter a valid 10-digit Indian mobile number (starting with 6–9).';
  }
  if (street.length < 5 || street.length > 200) {
    errors.delivery_street = 'Enter street, house no., and locality (at least 5 characters).';
  }
  if (city.length < 2 || city.length > 80) {
    errors.delivery_city = 'Enter a valid city name.';
  }
  if (st.length < 2 || st.length > 80) {
    errors.delivery_state = 'Enter a valid state name.';
  }
  if (!/^[1-9]\d{5}$/.test(pin)) {
    errors.delivery_pin_code = 'Enter a valid 6-digit Indian PIN code.';
  }
  if (pm !== 'cod' && pm !== 'upi') {
    errors.payment_method = 'Please select Cash on Delivery (COD) or UPI.';
  }
  return { errors, normalizedPhone: phone };
}

async function submitCustomerOrder(e) {
  e.preventDefault();
  if (state.submittingOrder) return;

  // Sync latest DOM values into checkoutForm before validating
  const fieldMap = {
    customer_name: 'co-customer-name',
    customer_phone: 'co-customer-phone',
    delivery_street: 'co-delivery-street',
    delivery_city: 'co-delivery-city',
    delivery_state: 'co-delivery-state',
    delivery_pin_code: 'co-delivery-pin',
    notes: 'co-order-notes'
  };
  for (const [key, domId] of Object.entries(fieldMap)) {
    const el = document.getElementById(domId);
    if (el) state.checkoutForm[key] = el.value;
  }

  if (state.cart.length === 0) {
    state.checkoutError = 'Your cart is empty.';
    refreshCartAndCatalogUI();
    return;
  }

  const { errors, normalizedPhone } = validateCheckoutForm();
  if (Object.keys(errors).length > 0) {
    state.checkoutFieldErrors = errors;
    state.checkoutError = 'Please correct the highlighted delivery or payment fields.';
    refreshCartAndCatalogUI();
    return;
  }

  if (!state.checkoutIdempotencyKey) {
    state.checkoutIdempotencyKey = generateIdempotencyKey();
  }

  state.submittingOrder = true;
  state.checkoutError = null;
  state.checkoutFieldErrors = {};
  const cartEl = document.getElementById('customer-cart-panel');
  if (cartEl) cartEl.innerHTML = renderStoreCartPanelHtml();

  try {
    const saveEl = document.getElementById('co-save-to-profile');
    const saveToProfile = isCustomerAuthenticated() && (saveEl ? saveEl.checked : state.checkoutForm.save_to_profile !== false);
    const res = await apiStore('/store/orders', 'POST', {
      customer_name: state.checkoutForm.customer_name.trim(),
      customer_phone: normalizedPhone,
      delivery_street: state.checkoutForm.delivery_street.trim(),
      delivery_city: state.checkoutForm.delivery_city.trim(),
      delivery_state: state.checkoutForm.delivery_state.trim(),
      delivery_pin_code: state.checkoutForm.delivery_pin_code.trim(),
      payment_method: state.checkoutForm.payment_method,
      notes: (state.checkoutForm.notes || '').trim(),
      idempotency_key: state.checkoutIdempotencyKey,
      save_to_profile: saveToProfile,
      items: state.cart.map(c => ({ product_id: c.product_id, quantity: c.quantity }))
    });

    const created = res.order;
    const trackingToken = created.tracking_token || getOrderTrackingToken(created.order_number);
    if (!created.customer_user_id) {
      state.customerOrders = [
        { order_number: created.order_number, tracking_token: trackingToken },
        ...state.customerOrders.filter(o => o.order_number !== created.order_number)
      ];
      saveCustomerOrders();
    } else if (!state.customerAccountOrderNumbers.includes(created.order_number)) {
      state.customerAccountOrderNumbers = [created.order_number, ...state.customerAccountOrderNumbers];
    }
    if (res.profile && isCustomerAuthenticated()) {
      state.customerUser = res.profile;
      localStorage.setItem('stockroom_customer_user', JSON.stringify(res.profile));
    }

    state.cart = [];
    saveCart();
    state.checkoutIdempotencyKey = null;
    state.lastOrderConfirmation = created;
    state.lastOrderPaymentInfo = res.payment_info || state.storePaymentConfig;
    state.upiPaymentBanner = null;
    state.checkoutForm = {
      customer_name: '',
      customer_phone: '',
      delivery_street: '',
      delivery_city: '',
      delivery_state: '',
      delivery_pin_code: '',
      payment_method: '',
      notes: '',
      save_to_profile: true
    };
    prefillCheckoutFromCustomerProfile(true);
    state.checkoutFieldErrors = {};

    if (created.payment_method === 'upi' && res.razorpay) {
      showToast('info', `Order ${created.order_number} created. Opening Razorpay UPI Checkout...`);
      await loadAndRenderStoreCatalog();
      openRazorpayUpiCheckout(created, trackingToken, res.razorpay);
      return;
    }

    showToast('success', `Order ${created.order_number} placed!`);
    await loadAndRenderStoreCatalog();
  } catch (err) {
    state.checkoutError = err.message || 'Unable to place your order. Please try again.';
    state.checkoutIdempotencyKey = null;
    showToast('error', state.checkoutError);
    await loadAndRenderStoreCatalog();
  } finally {
    state.submittingOrder = false;
    refreshCartAndCatalogUI();
  }
}

function updateStoredOrderInUI(updatedOrder, paymentInfo) {
  if (!updatedOrder) return;
  if (state.lastOrderConfirmation && state.lastOrderConfirmation.order_number === updatedOrder.order_number) {
    state.lastOrderConfirmation = {
      ...updatedOrder,
      tracking_token: state.lastOrderConfirmation.tracking_token || getOrderTrackingToken(updatedOrder.order_number)
    };
  }
  if (paymentInfo) {
    state.lastOrderPaymentInfo = paymentInfo;
  }
  const idx = (state.customerOrdersDetails || []).findIndex(o => o.order_number === updatedOrder.order_number);
  if (idx >= 0) {
    const existingToken = state.customerOrdersDetails[idx].tracking_token;
    state.customerOrdersDetails[idx] = {
      ...updatedOrder,
      tracking_token: existingToken || getOrderTrackingToken(updatedOrder.order_number),
      _payment_info: paymentInfo || state.storePaymentConfig
    };
  }
  refreshCartAndCatalogUI();
  if (state.storeTab === 'orders' && state.viewMode === 'store') {
    loadAndRenderCustomerOrders();
  }
}

function openRazorpayUpiCheckout(order, trackingToken, rzpPayload) {
  if (!order || !rzpPayload || !rzpPayload.razorpay_order_id || !rzpPayload.key_id) {
    state.upiPaymentBanner = {
      order_number: order?.order_number,
      type: 'error',
      message: 'Razorpay checkout configuration is missing for this order. Click Retry UPI Payment below.'
    };
    refreshCartAndCatalogUI();
    return;
  }

  if (typeof window.Razorpay !== 'function') {
    state.upiPaymentBanner = {
      order_number: order.order_number,
      type: 'error',
      message: 'Razorpay Checkout could not load (network unavailable). Please check your connection and click Retry UPI Payment.'
    };
    showToast('error', state.upiPaymentBanner.message);
    refreshCartAndCatalogUI();
    return;
  }

  let handledOutcome = false;
  const options = {
    key: rzpPayload.key_id,
    amount: rzpPayload.amount,
    currency: rzpPayload.currency || 'INR',
    name: rzpPayload.name || 'Quickstock',
    description: rzpPayload.description || `Order ${order.order_number}`,
    order_id: rzpPayload.razorpay_order_id,
    prefill: rzpPayload.prefill || {},
    theme: { color: '#18181b' },
    config: {
      display: {
        blocks: {
          upi: {
            name: 'Pay via UPI (Apps or QR)',
            instruments: [{ method: 'upi', flows: ['intent', 'qr'] }]
          }
        },
        sequence: ['block.upi'],
        preferences: { show_default_blocks: false }
      }
    },
    handler: async (response) => {
      handledOutcome = true;
      state.upiPaymentProcessing = order.order_number;
      state.upiPaymentBanner = {
        order_number: order.order_number,
        type: 'processing',
        message: 'Verifying payment signature and status with Razorpay server...'
      };
      refreshCartAndCatalogUI();

      try {
        const verifyRes = await apiStore(`/store/orders/${encodeURIComponent(order.order_number)}/verify-payment`, 'POST', {
          token: trackingToken,
          razorpay_order_id: response.razorpay_order_id,
          razorpay_payment_id: response.razorpay_payment_id,
          razorpay_signature: response.razorpay_signature
        });
        state.upiPaymentProcessing = null;
        const verifiedOrder = verifyRes.order;
        if (verifiedOrder.payment_status === 'PAID') {
          state.upiPaymentBanner = {
            order_number: order.order_number,
            type: 'success',
            message: verifyRes.message || 'UPI payment confirmed!'
          };
          showToast('success', `UPI payment confirmed for ${order.order_number}!`);
        } else {
          state.upiPaymentBanner = {
            order_number: order.order_number,
            type: 'info',
            message: verifyRes.message || 'Payment is still processing with UPI provider.'
          };
          showToast('info', state.upiPaymentBanner.message);
        }
        updateStoredOrderInUI(verifiedOrder);
      } catch (err) {
        state.upiPaymentProcessing = null;
        state.upiPaymentBanner = {
          order_number: order.order_number,
          type: 'error',
          message: err.message || 'Payment verification failed. Check payment status or retry.'
        };
        showToast('error', state.upiPaymentBanner.message);
        await syncOrderPayment(order.order_number, trackingToken, true);
      }
    },
    modal: {
      ondismiss: async () => {
        if (handledOutcome) return;
        handledOutcome = true;
        try {
          const failRes = await apiStore(`/store/orders/${encodeURIComponent(order.order_number)}/payment-failed`, 'POST', {
            token: trackingToken,
            action: 'dismissed',
            reason: 'Checkout window closed before completing UPI payment.'
          });
          state.upiPaymentBanner = {
            order_number: order.order_number,
            type: 'info',
            message: 'Checkout was closed before payment completed. Click Pay Now via UPI to complete payment.'
          };
          updateStoredOrderInUI(failRes.order);
        } catch (e) {
          refreshCartAndCatalogUI();
        }
      }
    }
  };

  try {
    const rzp = new window.Razorpay(options);
    rzp.on('payment.failed', async (failResp) => {
      if (handledOutcome) return;
      handledOutcome = true;
      const errDesc = failResp?.error?.description || failResp?.error?.reason || 'UPI payment failed at gateway.';
      const failedPid = failResp?.error?.metadata?.payment_id || '';
      try {
        const res = await apiStore(`/store/orders/${encodeURIComponent(order.order_number)}/payment-failed`, 'POST', {
          token: trackingToken,
          action: 'failed',
          reason: errDesc,
          razorpay_payment_id: failedPid
        });
        state.upiPaymentBanner = {
          order_number: order.order_number,
          type: 'error',
          message: errDesc
        };
        showToast('error', `UPI payment failed: ${errDesc}`);
        updateStoredOrderInUI(res.order);
      } catch (e) {
        state.upiPaymentBanner = {
          order_number: order.order_number,
          type: 'error',
          message: errDesc
        };
        refreshCartAndCatalogUI();
      }
    });
    rzp.open();
  } catch (openErr) {
    state.upiPaymentBanner = {
      order_number: order.order_number,
      type: 'error',
      message: openErr.message || 'Unable to open Razorpay Checkout.'
    };
    showToast('error', state.upiPaymentBanner.message);
    refreshCartAndCatalogUI();
  }
}

async function retryOrderPayment(orderNumber, trackingToken) {
  const token = trackingToken || getOrderTrackingToken(orderNumber);
  if (!token && !isCustomerAuthenticated()) {
    showToast('error', 'Tracking code missing for this order.');
    return;
  }
  state.upiPaymentProcessing = orderNumber;
  state.upiPaymentBanner = {
    order_number: orderNumber,
    type: 'processing',
    message: 'Preparing Razorpay UPI Checkout...'
  };
  refreshCartAndCatalogUI();

  try {
    const res = await apiStore(`/store/orders/${encodeURIComponent(orderNumber)}/retry-payment`, 'POST', { token });
    state.upiPaymentProcessing = null;
    if (res.already_paid) {
      state.upiPaymentBanner = { order_number: orderNumber, type: 'success', message: res.message };
      showToast('success', res.message);
      updateStoredOrderInUI(res.order, res.payment_info);
      return;
    }
    if (res.processing) {
      state.upiPaymentBanner = { order_number: orderNumber, type: 'info', message: res.message };
      showToast('info', res.message);
      updateStoredOrderInUI(res.order, res.payment_info);
      return;
    }
    state.upiPaymentBanner = null;
    updateStoredOrderInUI(res.order, res.payment_info);
    openRazorpayUpiCheckout(res.order, token, res.razorpay);
  } catch (err) {
    state.upiPaymentProcessing = null;
    state.upiPaymentBanner = {
      order_number: orderNumber,
      type: 'error',
      message: err.message || 'Could not start retry payment.'
    };
    showToast('error', state.upiPaymentBanner.message);
    refreshCartAndCatalogUI();
  }
}

async function syncOrderPayment(orderNumber, trackingToken, silent = false) {
  const token = trackingToken || getOrderTrackingToken(orderNumber);
  if (!token && !isCustomerAuthenticated()) return;
  try {
    const res = await apiStore(`/store/orders/${encodeURIComponent(orderNumber)}/sync-payment`, 'POST', { token });
    if (res.order) {
      if (!silent) {
        const pm = normalizePaymentStatus(res.order.payment_status, res.order.status);
        showToast(pm === 'PAID' ? 'success' : pm === 'FAILED' ? 'error' : 'info', res.message || `Payment status: ${pm}`);
      }
      updateStoredOrderInUI(res.order, res.payment_info);
    }
  } catch (err) {
    if (!silent) {
      showToast('error', err.message || 'Failed to sync payment status');
    }
  }
}

async function loadAndRenderCustomerOrders() {
  const main = document.getElementById('store-main-content');
  if (!main) return;

  state.customerOrdersLoading = true;
  const custSignedIn = isCustomerAuthenticated();
  const details = [];
  const seenNumbers = new Set();

  try {
    const payRes = await apiStore('/store/payment-config').catch(() => null);
    if (payRes) {
      state.storePaymentConfig = {
        gateway: payRes.gateway || 'razorpay',
        upi_configured: Boolean(payRes.upi_configured),
        webhook_configured: Boolean(payRes.webhook_configured),
        mode: payRes.mode || 'unconfigured',
        key_id: payRes.key_id || '',
        supported_upi_flows: payRes.supported_upi_flows || ['intent', 'qr']
      };
    }
  } catch (e) {}

  if (custSignedIn) {
    try {
      const myRes = await apiStore('/store/orders/my');
      const payInfo = myRes.payment_info || state.storePaymentConfig;
      state.customerAccountOrderNumbers = (myRes.orders || []).map(o => o.order_number);
      for (const ord of (myRes.orders || [])) {
        ord._payment_info = payInfo;
        ord._is_account_order = true;
        details.push(ord);
        seenNumbers.add(ord.order_number);
      }
    } catch (e) {}
  }

  // Load any local browser guest orders (never exposing another customer's account orders)
  if (state.customerOrders.length > 0) {
    const remainingRefs = state.customerOrders.filter(ref => !seenNumbers.has(ref.order_number));
    if (remainingRefs.length > 0) {
      const results = await Promise.all(
        remainingRefs.map(ref =>
          apiStore(`/store/orders/${encodeURIComponent(ref.order_number)}?token=${encodeURIComponent(ref.tracking_token)}`)
            .then(res => ({ order: res.order, payment_info: res.payment_info, tracking_token: ref.tracking_token }))
            .catch(() => null)
        )
      );
      for (const r of results) {
        if (r && r.order && !seenNumbers.has(r.order.order_number)) {
          r.order._payment_info = r.payment_info || state.storePaymentConfig;
          r.order._guest_tracking_token = r.tracking_token;
          r.order._is_unclaimed_guest = !r.order.customer_user_id;
          details.push(r.order);
          seenNumbers.add(r.order.order_number);
        }
      }
    }
  }

  state.customerOrdersDetails = details;
  state.customerOrdersLoading = false;

  const ordersBadgeEl = document.getElementById('my-orders-count-badge');
  if (ordersBadgeEl) {
    ordersBadgeEl.textContent = String(details.length);
    ordersBadgeEl.classList.toggle('hidden', details.length === 0);
  }

  const progressSteps = ['pending', 'confirmed', 'processing', 'ready', 'completed'];

  main.innerHTML = `
    <div class="max-w-4xl mx-auto space-y-6">
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 class="text-base font-bold text-zinc-900">My Online Orders</h1>
          <p class="text-xs text-zinc-500">
            ${custSignedIn
              ? `Order history for ${escapeHtml(state.customerUser.full_name)} (${escapeHtml(state.customerUser.email)})`
              : 'Live order status updates directly from Quickstock'}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button onclick="loadAndRenderCustomerOrders()" class="px-3.5 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 font-semibold text-xs rounded-xl transition-colors">
            Refresh Status
          </button>
          ${custSignedIn ? `
            <button onclick="switchStoreTab('profile')" class="px-3.5 py-1.5 bg-white hover:bg-zinc-50 text-zinc-700 border border-zinc-200 font-semibold text-xs rounded-xl transition-colors">
              My Profile
            </button>
          ` : `
            <button onclick="switchStoreTab('account')" class="px-3.5 py-1.5 bg-white hover:bg-zinc-50 text-zinc-800 border border-zinc-200 font-semibold text-xs rounded-xl transition-colors">
              Sign In for Saved History
            </button>
          `}
          <button onclick="switchStoreTab('catalog')" class="px-3.5 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
            ← Shop Products
          </button>
        </div>
      </div>

      ${custSignedIn ? `
        <!-- Link a Prior Guest Order Form -->
        <form onsubmit="handleClaimGuestOrderForm(event)" class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm space-y-2.5">
          <div>
            <p class="text-xs font-bold text-zinc-900">Link a Prior Guest Order</p>
            <p class="text-[11px] text-zinc-500">Placed an order earlier as a guest? Enter the order number and its verification tracking code to attach it to your account.</p>
          </div>
          <div class="flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-end">
            <div class="flex-1">
              <label class="block text-[11px] font-semibold text-zinc-600 mb-1">Order Number</label>
              <input type="text" id="claim-order-number" required placeholder="ORD-..."
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-mono">
            </div>
            <div class="flex-1">
              <label class="block text-[11px] font-semibold text-zinc-600 mb-1">Tracking Code</label>
              <input type="text" id="claim-tracking-token" required placeholder="Enter verification tracking code"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-mono">
            </div>
            <button type="submit" class="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors whitespace-nowrap">
              Link to Account
            </button>
          </div>
        </form>
      ` : `
        <!-- Lookup Guest Order Form -->
        <form onsubmit="lookupCustomerOrder(event)" class="bg-white p-4 rounded-2xl border border-zinc-200 shadow-sm flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-end">
          <div class="flex-1">
            <label class="block text-[11px] font-semibold text-zinc-600 mb-1">Order Number</label>
            <input type="text" id="lookup-order-number" required placeholder="ORD-..."
              class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-mono">
          </div>
          <div class="flex-1">
            <label class="block text-[11px] font-semibold text-zinc-600 mb-1">Tracking Code</label>
            <input type="text" id="lookup-tracking-token" required placeholder="Enter tracking code"
              class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-mono">
          </div>
          <button type="submit" class="px-4 py-2 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
            Track Order
          </button>
        </form>
      `}

      ${state.customerOrdersDetails.length === 0 ? `
        <div class="bg-white p-12 text-center rounded-2xl border border-zinc-200 shadow-sm">
          <p class="font-bold text-zinc-900 text-sm">No Orders Yet</p>
          <p class="text-xs text-zinc-500 mt-1 mb-4">
            ${custSignedIn
              ? 'Orders placed while signed in (or linked guest orders) will appear here.'
              : 'Orders you place in this browser or track above will appear here.'}
          </p>
          <button onclick="switchStoreTab('catalog')" class="px-4 py-2 bg-zinc-900 text-white font-semibold text-xs rounded-xl">
            Browse Products
          </button>
        </div>
      ` : `
        <div class="space-y-4">
          ${state.customerOrdersDetails.map(o => {
            const stepIdx = progressSteps.indexOf(o.status);
            return `
              <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm space-y-4">
                <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-zinc-100 pb-3">
                  <div>
                    <div class="flex flex-wrap items-center gap-2">
                      <span class="font-mono font-bold text-sm text-zinc-900">${escapeHtml(o.order_number)}</span>
                      ${renderOrderStatusBadge(o.status)}
                      ${o._is_unclaimed_guest ? `
                        <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-600 border border-zinc-200">
                          Guest Order
                        </span>
                      ` : ''}
                    </div>
                    <p class="text-xs text-zinc-500 mt-1">
                      Ordered for <span class="font-semibold text-zinc-800">${escapeHtml(o.customer_name)}</span> · ${escapeHtml((o.created_at || '').slice(0, 19).replace('T', ' '))}
                    </p>
                    <div class="mt-2 flex flex-wrap items-center gap-2">
                      <span class="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-800 border border-zinc-200">
                        Method: ${escapeHtml(formatPaymentMethodLabel(o.payment_method))}
                      </span>
                      ${renderPaymentStatusBadge(o.payment_status, o.status)}
                      ${o.razorpay_payment_id ? `
                        <span class="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
                          TXN: ${escapeHtml(o.razorpay_payment_id)}
                        </span>
                      ` : ''}
                    </div>
                    ${o.notes ? `<p class="text-[11px] text-zinc-500 mt-1">Note: "${escapeHtml(o.notes)}"</p>` : ''}
                  </div>
                  <div class="sm:text-right flex flex-col sm:items-end gap-1.5">
                    <div>
                      <p class="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold">Order Total</p>
                      <p class="text-lg font-bold text-zinc-900">₹${Number(o.total_amount).toFixed(2)}</p>
                    </div>
                    ${custSignedIn && o._is_unclaimed_guest && o._guest_tracking_token ? `
                      <button type="button" onclick="claimGuestOrderToAccount('${escapeHtml(o.order_number)}', '${escapeHtml(o._guest_tracking_token)}')"
                        class="px-2.5 py-1 bg-zinc-900 hover:bg-zinc-800 text-white text-[11px] font-semibold rounded-lg transition-colors">
                        Link to My Account
                      </button>
                    ` : ''}
                  </div>
                </div>

                <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-100">
                  <p class="text-[10px] font-bold uppercase tracking-wider text-zinc-400 mb-0.5">Delivery Address</p>
                  ${renderOrderAddressHtml(o)}
                </div>

                ${o.payment_method === 'upi' ? renderUpiNextStepHtml(o._payment_info || state.storePaymentConfig, o.total_amount, o) : ''}

                ${o.status === 'cancelled' ? `
                  <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
                    This order was cancelled.
                  </div>
                ` : `
                  <div class="grid grid-cols-5 gap-1.5 text-center">
                    ${progressSteps.map((st, idx) => {
                      const done = stepIdx >= idx;
                      return `
                        <div class="p-2 rounded-xl border text-[10px] font-semibold ${done ? 'bg-zinc-900 text-white border-zinc-900' : 'bg-zinc-50 text-zinc-400 border-zinc-200'}">
                          ${ORDER_STATUS_META[st].label}
                        </div>
                      `;
                    }).join('')}
                  </div>
                `}

                <div class="divide-y divide-zinc-100 text-xs">
                  ${(o.items || []).map(it => `
                    <div class="py-2 flex items-center justify-between">
                      <div>
                        <span class="font-semibold text-zinc-900">${escapeHtml(it.product_name)}</span>
                        <span class="text-zinc-400 ml-1.5">× ${it.quantity}</span>
                      </div>
                      <span class="font-semibold text-zinc-900">₹${Number(it.subtotal).toFixed(2)}</span>
                    </div>
                  `).join('')}
                </div>
              </div>
            `;
          }).join('')}
        </div>
      `}
    </div>
  `;
}

async function lookupCustomerOrder(e) {
  e.preventDefault();
  const orderNumber = (document.getElementById('lookup-order-number')?.value || '').trim();
  const token = (document.getElementById('lookup-tracking-token')?.value || '').trim();
  if (!orderNumber || !token) return;

  try {
    const res = await apiStore(`/store/orders/${encodeURIComponent(orderNumber)}?token=${encodeURIComponent(token)}`);
    state.customerOrders = [
      { order_number: res.order.order_number, tracking_token: token },
      ...state.customerOrders.filter(o => o.order_number !== res.order.order_number)
    ];
    saveCustomerOrders();
    showToast('success', `Loaded order ${res.order.order_number}`);
    await loadAndRenderCustomerOrders();
  } catch (err) {
    showToast('error', err.message || 'Order not found');
  }
}

async function claimGuestOrderToAccount(orderNumber, trackingToken) {
  try {
    const res = await apiStore('/store/orders/claim', 'POST', {
      order_number: orderNumber,
      tracking_token: trackingToken
    });
    state.customerOrders = state.customerOrders.filter(o => o.order_number !== orderNumber);
    saveCustomerOrders();
    if (!state.customerAccountOrderNumbers.includes(orderNumber)) {
      state.customerAccountOrderNumbers = [orderNumber, ...state.customerAccountOrderNumbers];
    }
    showToast('success', res.message || `Order ${orderNumber} linked to your account!`);
    await loadAndRenderCustomerOrders();
  } catch (err) {
    showToast('error', err.message || 'Could not link guest order');
  }
}

async function handleClaimGuestOrderForm(e) {
  e.preventDefault();
  const orderNumber = (document.getElementById('claim-order-number')?.value || '').trim();
  const trackingToken = (document.getElementById('claim-tracking-token')?.value || '').trim();
  if (!orderNumber || !trackingToken) return;
  await claimGuestOrderToAccount(orderNumber, trackingToken);
}

function setCustomerAuthMode(mode) {
  state.customerAuthMode = mode;
  state.customerAuthError = null;
  state.customerOtpChallenge = null;
  renderCustomerAccountView();
}

function setCustomerLoginViaOtp(useOtp) {
  state.customerLoginViaOtp = Boolean(useOtp);
  state.customerAuthError = null;
  state.customerOtpChallenge = null;
  renderCustomerAccountView();
}

function renderCustomerAccountView() {
  const main = document.getElementById('store-main-content');
  if (!main) return;
  const ch = state.customerOtpChallenge;
  const cd = getOtpCooldownRemaining(ch);

  main.innerHTML = `
    <div class="max-w-md mx-auto bg-white rounded-3xl border border-zinc-200 shadow-sm p-6 sm:p-7 space-y-5">
      <div class="text-center">
        <div class="w-10 h-10 rounded-xl bg-zinc-900 text-white font-bold text-base flex items-center justify-center mx-auto mb-2.5">
          Q
        </div>
        <h1 class="text-lg font-bold text-zinc-900">Customer Account</h1>
        <p class="text-xs text-zinc-500 mt-0.5">Save your delivery address and view your Quickstock order history</p>
      </div>

      <div class="flex p-1 bg-zinc-100 rounded-xl text-xs font-semibold">
        <button type="button" onclick="setCustomerAuthMode('login')"
          class="flex-1 py-1.5 rounded-lg transition-all ${state.customerAuthMode === 'login' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-500 hover:text-zinc-900'}">
          Sign In
        </button>
        <button type="button" onclick="setCustomerAuthMode('signup')"
          class="flex-1 py-1.5 rounded-lg transition-all ${state.customerAuthMode === 'signup' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-500 hover:text-zinc-900'}">
          Create Account
        </button>
        <button type="button" onclick="setCustomerAuthMode('forgot')"
          class="flex-1 py-1.5 rounded-lg transition-all ${state.customerAuthMode === 'forgot' ? 'bg-white text-zinc-900 shadow-xs' : 'text-zinc-500 hover:text-zinc-900'}">
          Forgot Password?
        </button>
      </div>

      ${state.customerAuthError ? `
        <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
          ${escapeHtml(state.customerAuthError)}
        </div>
      ` : ''}

      ${state.customerAuthMode === 'login' ? (
        ch && ch.purpose === 'customer_login' ? `
          <form onsubmit="handleCustomerVerifyOtp(event)" class="space-y-3.5">
            <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs text-zinc-700 space-y-1">
              <p class="font-semibold text-zinc-900">Enter 6-Digit Verification Code</p>
              <p class="text-[11px]">${escapeHtml(ch.message)}</p>
              <p class="text-[10px] text-zinc-500">Single-use code expires in 5 minutes (max 5 attempts).</p>
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">6-Digit OTP Code *</label>
              <input type="text" id="cust-otp-code" required maxlength="6" inputmode="numeric" pattern="\\d{6}" placeholder="123456"
                class="w-full text-center tracking-[0.35em] font-mono text-sm py-2.5 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
            <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
              class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
              ${state.customerAuthSubmitting ? 'Verifying...' : 'Verify OTP & Sign In'}
            </button>
            <div class="flex items-center justify-between text-[11px] pt-1">
              <button type="button" onclick="state.customerOtpChallenge = null; state.customerAuthError = null; renderCustomerAccountView();"
                class="text-zinc-500 hover:text-zinc-900 font-semibold">← Back</button>
              <button type="button" onclick="handleResendOtp('customer')" ${cd > 0 ? 'disabled' : ''}
                class="text-zinc-800 hover:underline font-semibold disabled:text-zinc-400">
                ${cd > 0 ? `Resend in ${cd}s` : 'Resend Code'}
              </button>
            </div>
          </form>
        ` : `
          <div class="space-y-3.5">
            <div class="flex items-center justify-between text-[11px] bg-zinc-50 p-2 rounded-xl border border-zinc-200">
              <span class="text-zinc-600 font-medium">Sign-in method:</span>
              <div class="flex gap-1.5">
                <button type="button" onclick="setCustomerLoginViaOtp(false)"
                  class="px-2.5 py-1 rounded-lg font-semibold ${!state.customerLoginViaOtp ? 'bg-zinc-900 text-white' : 'text-zinc-600 hover:bg-zinc-200'}">
                  Password${state.otpConfig.otp_configured ? ' + OTP' : ''}
                </button>
                <button type="button" onclick="setCustomerLoginViaOtp(true)"
                  class="px-2.5 py-1 rounded-lg font-semibold ${state.customerLoginViaOtp ? 'bg-zinc-900 text-white' : 'text-zinc-600 hover:bg-zinc-200'}">
                  OTP Code
                </button>
              </div>
            </div>

            ${state.customerLoginViaOtp ? `
              ${renderOtpMissingBannerHtml()}
              <form onsubmit="handleCustomerRequestLoginOtp(event)" class="space-y-3.5">
                <div>
                  <label class="block text-xs font-semibold text-zinc-700 mb-1">Registered Email or Mobile Number *</label>
                  <input type="text" id="cust-otp-ident" required placeholder="you@example.com or 9876543210"
                    class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
                </div>
                <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
                  class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
                  ${state.customerAuthSubmitting ? 'Sending Code...' : 'Send Sign-In OTP'}
                </button>
              </form>
            ` : `
              <form onsubmit="handleCustomerLogin(event)" class="space-y-3.5">
                <div>
                  <label class="block text-xs font-semibold text-zinc-700 mb-1">Email Address *</label>
                  <input type="email" id="cust-login-email" required autocomplete="email" placeholder="you@example.com"
                    class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
                </div>
                <div>
                  <div class="flex justify-between items-center mb-1">
                    <label class="text-xs font-semibold text-zinc-700">Password *</label>
                    <button type="button" onclick="setCustomerAuthMode('forgot')" class="text-[11px] text-zinc-900 hover:underline">Forgot password?</button>
                  </div>
                  <input type="password" id="cust-login-password" required autocomplete="current-password" placeholder="Enter your password"
                    class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
                </div>
                <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
                  class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
                  ${state.customerAuthSubmitting ? 'Signing In...' : 'Sign In to Shop'}
                </button>
              </form>
            `}
          </div>
        `
      ) : state.customerAuthMode === 'signup' ? (
        ch && ch.purpose === 'customer_register' ? `
          <form onsubmit="handleCustomerVerifyOtp(event)" class="space-y-3.5">
            <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs text-zinc-700 space-y-1">
              <p class="font-semibold text-zinc-900">Verify Your Email / Phone to Activate Account</p>
              <p class="text-[11px]">${escapeHtml(ch.message)}</p>
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">6-Digit OTP Code *</label>
              <input type="text" id="cust-otp-code" required maxlength="6" inputmode="numeric" pattern="\\d{6}" placeholder="123456"
                class="w-full text-center tracking-[0.35em] font-mono text-sm py-2.5 px-3 rounded-xl border border-zinc-200">
            </div>
            <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
              class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
              ${state.customerAuthSubmitting ? 'Verifying...' : 'Verify OTP & Create Account'}
            </button>
            <div class="flex items-center justify-between text-[11px] pt-1">
              <button type="button" onclick="state.customerOtpChallenge = null; state.customerAuthError = null; renderCustomerAccountView();"
                class="text-zinc-500 hover:text-zinc-900 font-semibold">← Edit Details</button>
              <button type="button" onclick="handleResendOtp('customer')" ${cd > 0 ? 'disabled' : ''}
                class="text-zinc-800 hover:underline font-semibold disabled:text-zinc-400">
                ${cd > 0 ? `Resend in ${cd}s` : 'Resend Code'}
              </button>
            </div>
          </form>
        ` : `
          <form onsubmit="handleCustomerSignup(event)" class="space-y-3">
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Full Name *</label>
              <input type="text" id="cust-signup-name" required minlength="2" maxlength="100" placeholder="e.g. Ananya Iyer"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Email Address *</label>
              <input type="email" id="cust-signup-email" required autocomplete="email" placeholder="ananya@example.com"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Mobile Number (India, optional)</label>
              <input type="tel" id="cust-signup-phone" maxlength="15" placeholder="10-digit mobile (e.g. 9876543210)"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Password (min 6 characters) *</label>
              <input type="password" id="cust-signup-password" required minlength="6" autocomplete="new-password" placeholder="••••••••"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
            <div class="pt-1 border-t border-zinc-100 space-y-2">
              <p class="text-[11px] font-semibold text-zinc-500">Saved Delivery Address (Optional)</p>
              <input type="text" id="cust-signup-street" maxlength="200" placeholder="House / Street / Locality"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
              <div class="grid grid-cols-2 gap-2">
                <input type="text" id="cust-signup-city" maxlength="80" placeholder="City"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
                <input type="text" id="cust-signup-state" maxlength="80" placeholder="State"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
              </div>
              <input type="text" id="cust-signup-pin" maxlength="6" inputmode="numeric" placeholder="6-digit PIN Code"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-mono">
            </div>
            <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
              class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
              ${state.customerAuthSubmitting ? 'Creating Account...' : 'Create Customer Account'}
            </button>
          </form>
        `
      ) : (
        ch && ch.purpose === 'password_reset' ? `
          <form onsubmit="handleCustomerResetPasswordWithOtp(event)" class="space-y-3.5">
            <div class="p-3 rounded-xl bg-zinc-50 border border-zinc-200 text-xs text-zinc-700 space-y-1">
              <p class="font-semibold text-zinc-900">Verify OTP & Reset Password</p>
              <p class="text-[11px]">${escapeHtml(ch.message)}</p>
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">6-Digit OTP Code *</label>
              <input type="text" id="cust-reset-otp" required maxlength="6" inputmode="numeric" pattern="\\d{6}" placeholder="123456"
                class="w-full text-center tracking-[0.35em] font-mono text-sm py-2 px-3 rounded-xl border border-zinc-200">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">New Password (min 6 characters) *</label>
              <input type="password" id="cust-reset-new-pwd" required minlength="6" placeholder="New password"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Confirm New Password *</label>
              <input type="password" id="cust-reset-confirm-pwd" required minlength="6" placeholder="Confirm new password"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
            </div>
            <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
              class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
              ${state.customerAuthSubmitting ? 'Resetting...' : 'Verify OTP & Reset Password'}
            </button>
            <div class="flex items-center justify-between text-[11px]">
              <button type="button" onclick="state.customerOtpChallenge = null; state.customerAuthError = null; renderCustomerAccountView();"
                class="text-zinc-500 hover:text-zinc-900 font-semibold">← Request New Code</button>
              <button type="button" onclick="handleResendOtp('customer')" ${cd > 0 ? 'disabled' : ''}
                class="text-zinc-800 hover:underline font-semibold disabled:text-zinc-400">
                ${cd > 0 ? `Resend in ${cd}s` : 'Resend Code'}
              </button>
            </div>
          </form>
        ` : `
          <div class="space-y-3.5">
            ${renderOtpMissingBannerHtml()}
            <form onsubmit="handleCustomerRequestResetOtp(event)" class="space-y-3.5">
              <div>
                <label class="block text-xs font-semibold text-zinc-700 mb-1">Registered Email or Mobile Number *</label>
                <input type="text" id="cust-forgot-ident" required placeholder="you@example.com or 9876543210"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
              </div>
              <button type="submit" ${state.customerAuthSubmitting ? 'disabled' : ''}
                class="w-full py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
                ${state.customerAuthSubmitting ? 'Sending Reset OTP...' : 'Send Password Reset OTP'}
              </button>
            </form>
          </div>
        `
      )}

      <div class="pt-3 border-t border-zinc-100 text-center">
        <button type="button" onclick="switchStoreTab('catalog')"
          class="w-full py-2 px-4 bg-zinc-50 hover:bg-zinc-100 text-zinc-800 font-semibold text-xs rounded-xl border border-zinc-200 transition-colors">
          Continue Browsing as Guest →
        </button>
      </div>
    </div>
  `;
}

async function handleCustomerLogin(e) {
  e.preventDefault();
  if (state.customerAuthSubmitting) return;
  const email = (document.getElementById('cust-login-email')?.value || '').trim();
  const password = document.getElementById('cust-login-password')?.value || '';

  state.customerAuthSubmitting = true;
  state.customerAuthError = null;
  renderCustomerAccountView();

  try {
    const res = await apiStore('/store/auth/login', 'POST', { email, password });
    state.customerAuthSubmitting = false;
    if (res.otp_required && res.challenge_token) {
      state.customerOtpChallenge = {
        challenge_token: res.challenge_token,
        purpose: 'customer_login',
        channel: res.channel || 'email',
        message: res.message,
        cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
      };
      showToast('info', res.message);
      renderCustomerAccountView();
      return;
    }
    saveCustomerSession(res.token, res.customer);
    state.customerOtpChallenge = null;
    state.storeTab = state.cart.length > 0 ? 'catalog' : 'orders';
    showToast('success', res.message || 'Signed in!');
    renderApp();
  } catch (err) {
    state.customerAuthSubmitting = false;
    state.customerAuthError = err.message || 'Sign in failed';
    renderCustomerAccountView();
  }
}

async function handleCustomerRequestLoginOtp(e) {
  e.preventDefault();
  const identity = (document.getElementById('cust-otp-ident')?.value || '').trim();
  if (!identity) return;
  state.customerAuthSubmitting = true;
  state.customerAuthError = null;
  renderCustomerAccountView();
  try {
    const res = await apiStore('/store/auth/otp/request', 'POST', { identity, purpose: 'customer_login' });
    state.customerAuthSubmitting = false;
    state.customerOtpChallenge = {
      challenge_token: res.challenge_token,
      purpose: 'customer_login',
      channel: res.channel || 'email',
      message: res.message,
      cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
    };
    showToast('info', res.message);
    renderCustomerAccountView();
  } catch (err) {
    state.customerAuthSubmitting = false;
    state.customerAuthError = err.message || 'Could not send OTP';
    renderCustomerAccountView();
  }
}

async function handleCustomerVerifyOtp(e) {
  e.preventDefault();
  const code = (document.getElementById('cust-otp-code')?.value || '').trim();
  const ch = state.customerOtpChallenge;
  if (!ch || !code) return;
  state.customerAuthSubmitting = true;
  state.customerAuthError = null;
  renderCustomerAccountView();
  try {
    const res = await apiStore('/store/auth/otp/verify', 'POST', { challenge_token: ch.challenge_token, code });
    state.customerAuthSubmitting = false;
    state.customerOtpChallenge = null;
    saveCustomerSession(res.token, res.customer);
    state.storeTab = state.cart.length > 0 ? 'catalog' : 'orders';
    showToast('success', res.message || 'Signed in!');
    renderApp();
  } catch (err) {
    state.customerAuthSubmitting = false;
    state.customerAuthError = err.message || 'Invalid verification code';
    renderCustomerAccountView();
  }
}

async function handleCustomerSignup(e) {
  e.preventDefault();
  if (state.customerAuthSubmitting) return;
  const full_name = (document.getElementById('cust-signup-name')?.value || '').trim();
  const email = (document.getElementById('cust-signup-email')?.value || '').trim();
  const phone = (document.getElementById('cust-signup-phone')?.value || '').trim();
  const password = document.getElementById('cust-signup-password')?.value || '';
  const delivery_street = (document.getElementById('cust-signup-street')?.value || '').trim();
  const delivery_city = (document.getElementById('cust-signup-city')?.value || '').trim();
  const delivery_state = (document.getElementById('cust-signup-state')?.value || '').trim();
  const delivery_pin_code = (document.getElementById('cust-signup-pin')?.value || '').trim();

  state.customerAuthSubmitting = true;
  state.customerAuthError = null;
  renderCustomerAccountView();

  try {
    const res = await apiStore('/store/auth/register', 'POST', {
      full_name, email, phone, password,
      delivery_street, delivery_city, delivery_state, delivery_pin_code
    });
    state.customerAuthSubmitting = false;
    if (res.otp_required && res.challenge_token) {
      state.customerOtpChallenge = {
        challenge_token: res.challenge_token,
        purpose: 'customer_register',
        channel: res.channel || 'email',
        message: res.message,
        cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
      };
      showToast('info', res.message);
      renderCustomerAccountView();
      return;
    }
    saveCustomerSession(res.token, res.customer);
    state.customerOtpChallenge = null;
    state.storeTab = state.cart.length > 0 ? 'catalog' : 'orders';
    showToast('success', res.message || 'Customer account created!');
    renderApp();
  } catch (err) {
    state.customerAuthSubmitting = false;
    state.customerAuthError = err.message || 'Could not create account';
    renderCustomerAccountView();
  }
}

async function handleCustomerRequestResetOtp(e) {
  e.preventDefault();
  const identity = (document.getElementById('cust-forgot-ident')?.value || '').trim();
  if (!identity) return;
  state.customerAuthSubmitting = true;
  state.customerAuthError = null;
  renderCustomerAccountView();
  try {
    const res = await apiStore('/store/auth/otp/request', 'POST', { identity, purpose: 'password_reset' });
    state.customerAuthSubmitting = false;
    state.customerOtpChallenge = {
      challenge_token: res.challenge_token,
      purpose: 'password_reset',
      channel: res.channel || 'email',
      message: res.message,
      cooldownUntil: Date.now() + ((res.resend_after_seconds || 30) * 1000)
    };
    showToast('info', res.message);
    renderCustomerAccountView();
  } catch (err) {
    state.customerAuthSubmitting = false;
    state.customerAuthError = err.message || 'Could not send reset OTP';
    renderCustomerAccountView();
  }
}

async function handleCustomerResetPasswordWithOtp(e) {
  e.preventDefault();
  const code = (document.getElementById('cust-reset-otp')?.value || '').trim();
  const newPwd = document.getElementById('cust-reset-new-pwd')?.value || '';
  const confirmPwd = document.getElementById('cust-reset-confirm-pwd')?.value || '';
  if (newPwd !== confirmPwd) {
    state.customerAuthError = 'New passwords do not match.';
    renderCustomerAccountView();
    return;
  }
  const ch = state.customerOtpChallenge;
  if (!ch) return;
  state.customerAuthSubmitting = true;
  state.customerAuthError = null;
  renderCustomerAccountView();
  try {
    const res = await apiStore('/store/auth/otp/reset-password', 'POST', {
      challenge_token: ch.challenge_token,
      code,
      new_password: newPwd
    });
    state.customerAuthSubmitting = false;
    state.customerOtpChallenge = null;
    state.customerAuthMode = 'login';
    showToast('success', res.message || 'Password reset successfully!');
    renderCustomerAccountView();
  } catch (err) {
    state.customerAuthSubmitting = false;
    state.customerAuthError = err.message || 'Could not reset password';
    renderCustomerAccountView();
  }
}

function handleCustomerLogout() {
  clearCustomerSession(true);
  renderApp();
}

async function renderCustomerProfileView() {
  const main = document.getElementById('store-main-content');
  if (!main) return;
  if (!isCustomerAuthenticated()) {
    state.storeTab = 'account';
    renderCustomerAccountView();
    return;
  }

  try {
    const res = await apiStore('/store/profile');
    if (res.profile) {
      state.customerUser = res.profile;
      localStorage.setItem('stockroom_customer_user', JSON.stringify(res.profile));
    }
  } catch (err) {
    if (!isCustomerAuthenticated()) {
      state.storeTab = 'account';
      renderCustomerAccountView();
      return;
    }
  }

  const p = state.customerUser || {};
  main.innerHTML = `
    <div class="max-w-2xl mx-auto space-y-5">
      <div class="bg-white p-5 rounded-2xl border border-zinc-200 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 class="text-base font-bold text-zinc-900">Customer Profile & Saved Address</h1>
          <p class="text-xs text-zinc-500">Details saved here are automatically prefilled during checkout</p>
        </div>
        <div class="flex items-center gap-2">
          <button onclick="switchStoreTab('orders')" class="px-3.5 py-1.5 bg-zinc-100 hover:bg-zinc-200 text-zinc-800 font-semibold text-xs rounded-xl transition-colors">
            My Orders
          </button>
          <button onclick="switchStoreTab('catalog')" class="px-3.5 py-1.5 bg-zinc-900 hover:bg-zinc-800 text-white font-semibold text-xs rounded-xl transition-colors">
            ← Shop Products
          </button>
        </div>
      </div>

      <div class="bg-white p-6 rounded-2xl border border-zinc-200 shadow-sm space-y-4">
        ${state.customerProfileError ? `
          <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
            ${escapeHtml(state.customerProfileError)}
          </div>
        ` : ''}
        ${state.customerProfileSuccess ? `
          <div class="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">
            ${escapeHtml(state.customerProfileSuccess)}
          </div>
        ` : ''}

        <form onsubmit="handleSaveCustomerProfile(event)" class="space-y-4">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Full Name *</label>
              <input type="text" id="prof-full-name" required minlength="2" maxlength="100" value="${escapeHtml(p.full_name || '')}"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
            </div>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Email Address</label>
              <input type="email" disabled value="${escapeHtml(p.email || '')}"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 bg-zinc-50 text-zinc-500">
            </div>
          </div>

          <div>
            <label class="block text-xs font-semibold text-zinc-700 mb-1">Mobile Number (India)</label>
            <input type="tel" id="prof-phone" maxlength="15" value="${escapeHtml(p.phone || '')}" placeholder="10-digit mobile (e.g. 9876543210)"
              class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-zinc-900/10">
          </div>

          <div class="pt-2 border-t border-zinc-100 space-y-3">
            <p class="text-[11px] font-bold uppercase tracking-wider text-zinc-500">Saved Delivery Address</p>
            <div>
              <label class="block text-xs font-semibold text-zinc-700 mb-1">Street / House No. & Locality</label>
              <input type="text" id="prof-street" maxlength="200" value="${escapeHtml(p.delivery_street || '')}" placeholder="House/Flat No., Building, Street"
                class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
            </div>
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label class="block text-xs font-semibold text-zinc-700 mb-1">City</label>
                <input type="text" id="prof-city" maxlength="80" value="${escapeHtml(p.delivery_city || '')}" placeholder="City"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-700 mb-1">State</label>
                <input type="text" id="prof-state" maxlength="80" value="${escapeHtml(p.delivery_state || '')}" placeholder="State"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200">
              </div>
              <div>
                <label class="block text-xs font-semibold text-zinc-700 mb-1">PIN Code</label>
                <input type="text" id="prof-pin" maxlength="6" inputmode="numeric" value="${escapeHtml(p.delivery_pin_code || '')}" placeholder="6-digit PIN"
                  class="w-full text-xs py-2 px-3 rounded-xl border border-zinc-200 font-mono">
              </div>
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-3 pt-2">
            <button type="button" onclick="handleCustomerLogout()"
              class="px-4 py-2 border border-rose-200 text-rose-700 hover:bg-rose-50 font-semibold text-xs rounded-xl transition-colors">
              Sign Out
            </button>
            <button type="submit" ${state.customerProfileSaving ? 'disabled' : ''}
              class="px-5 py-2.5 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-white font-semibold text-xs rounded-xl transition-colors">
              ${state.customerProfileSaving ? 'Saving Profile...' : 'Save Profile'}
            </button>
          </div>
        </form>
      </div>
    </div>
  `;
}

async function handleSaveCustomerProfile(e) {
  e.preventDefault();
  if (state.customerProfileSaving) return;

  const full_name = (document.getElementById('prof-full-name')?.value || '').trim();
  const phone = (document.getElementById('prof-phone')?.value || '').trim();
  const delivery_street = (document.getElementById('prof-street')?.value || '').trim();
  const delivery_city = (document.getElementById('prof-city')?.value || '').trim();
  const delivery_state = (document.getElementById('prof-state')?.value || '').trim();
  const delivery_pin_code = (document.getElementById('prof-pin')?.value || '').trim();

  state.customerProfileSaving = true;
  state.customerProfileError = null;
  state.customerProfileSuccess = null;
  renderCustomerProfileView();

  try {
    const res = await apiStore('/store/profile', 'PUT', {
      full_name, phone, delivery_street, delivery_city, delivery_state, delivery_pin_code
    });
    state.customerUser = res.profile;
    localStorage.setItem('stockroom_customer_user', JSON.stringify(res.profile));
    prefillCheckoutFromCustomerProfile(true);
    state.customerProfileSaving = false;
    state.customerProfileSuccess = res.message || 'Profile saved successfully.';
    showToast('success', state.customerProfileSuccess);
    renderApp();
  } catch (err) {
    state.customerProfileSaving = false;
    state.customerProfileError = err.message || 'Failed to update profile';
    renderCustomerProfileView();
  }
}

document.addEventListener('DOMContentLoaded', () => {
  renderApp();
});
