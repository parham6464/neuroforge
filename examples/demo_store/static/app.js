(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = {
    products: [],
    selectedId: null,
    lastOrder: null,
    lastPhone: "",
    pendingKey: null,
    pendingSignature: "",
  };

  const PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹";
  const formatNumber = (value) => new Intl.NumberFormat("fa-IR").format(Number(value) || 0);
  const formatPrice = (value) => `${formatNumber(value)} تومان`;
  const toEnglishDigits = (value) =>
    String(value || "")
      .replace(/[۰-۹]/g, (d) => String(PERSIAN_DIGITS.indexOf(d)))
      .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));

  function makeElement(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function newIdempotencyKey() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return "ord_" + window.crypto.randomUUID().replace(/-/g, "");
    }
    return "ord_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }

  async function api(path, options) {
    let response;
    try {
      response = await fetch(path, options);
    } catch (_networkError) {
      const error = new Error("ارتباط با سرور برقرار نشد. لطفاً دوباره تلاش کنید.");
      error.code = "network_error";
      throw error;
    }
    let data = null;
    try {
      data = await response.json();
    } catch (_parseError) {
      data = null;
    }
    if (!response.ok) {
      const error = new Error((data && data.error) || "خطایی رخ داد. لطفاً دوباره تلاش کنید.");
      error.status = response.status;
      error.code = data && data.code;
      throw error;
    }
    return data;
  }

  function setFieldInvalid(field, invalid) {
    if (!field) return;
    if (invalid) field.setAttribute("aria-invalid", "true");
    else field.removeAttribute("aria-invalid");
  }

  function showFormError(message, field) {
    const box = $("form-error");
    box.textContent = message;
    box.hidden = false;
    if (field) field.focus();
  }

  function clearFormError() {
    const box = $("form-error");
    box.hidden = true;
    box.textContent = "";
    ["customer_name", "phone", "product_id", "quantity"].forEach((id) => setFieldInvalid($(id), false));
  }

  // ------------------------------------------------------------ products
  function renderProducts() {
    const grid = $("products");
    grid.replaceChildren();
    if (!state.products.length) {
      grid.append(makeElement("p", "loading", "در حال حاضر محصولی برای فروش موجود نیست."));
      return;
    }
    state.products.forEach((product) => {
      const card = makeElement("article", "product-card");
      if (product.id === state.selectedId) card.classList.add("is-selected");
      card.append(makeElement("div", "product-swatch"));
      card.append(makeElement("h3", "", product.name));
      card.append(makeElement("p", "product-desc", product.description));
      const meta = makeElement("div", "product-meta");
      meta.append(makeElement("span", "price", formatPrice(product.price)));
      const stock = makeElement("span", "stock", product.stock > 0 ? `موجودی: ${formatNumber(product.stock)}` : "ناموجود");
      if (product.stock <= 0) stock.classList.add("is-out");
      meta.append(stock);
      card.append(meta);
      const button = makeElement("button", "btn-small", product.stock > 0 ? "انتخاب این محصول" : "ناموجود");
      button.type = "button";
      button.disabled = product.stock <= 0;
      button.addEventListener("click", () => {
        $("product_id").value = String(product.id);
        state.selectedId = product.id;
        renderProducts();
        clearFormError();
        $("customer_name").focus();
        $("order-form").scrollIntoView({ behavior: "smooth", block: "start" });
      });
      card.append(button);
      grid.append(card);
    });
  }

  function renderProductSelect() {
    const select = $("product_id");
    const previous = select.value || (state.selectedId ? String(state.selectedId) : "");
    select.replaceChildren();
    const placeholder = makeElement("option", "", "یک محصول انتخاب کنید");
    placeholder.value = "";
    select.append(placeholder);
    state.products.forEach((product) => {
      const option = makeElement(
        "option",
        "",
        `${product.name} — ${formatPrice(product.price)} (${product.stock > 0 ? "موجودی " + formatNumber(product.stock) : "ناموجود"})`
      );
      option.value = String(product.id);
      option.disabled = product.stock <= 0;
      select.append(option);
    });
    if (previous && state.products.some((p) => String(p.id) === previous)) {
      select.value = previous;
    }
  }

  async function loadProducts() {
    const grid = $("products");
    if (!state.products.length) {
      grid.replaceChildren(makeElement("p", "loading", "در حال بارگذاری منو…"));
    }
    try {
      const data = await api("/api/products");
      state.products = Array.isArray(data.products) ? data.products : [];
      if (state.selectedId && !state.products.some((p) => p.id === state.selectedId)) state.selectedId = null;
      renderProductSelect();
      renderProducts();
    } catch (error) {
      grid.replaceChildren();
      const box = makeElement("p", "load-error", `بارگذاری منو ناموفق بود: ${error.message}`);
      box.setAttribute("role", "alert");
      grid.append(box);
    }
  }

  // ------------------------------------------------------------ order form
  function readForm() {
    return {
      customerName: $("customer_name").value.trim(),
      phoneRaw: $("phone").value.trim(),
      phone: toEnglishDigits($("phone").value.trim()),
      productId: Number($("product_id").value || 0),
      quantity: Number($("quantity").value || 0),
    };
  }

  function validateForm(values) {
    ["customer_name", "phone", "product_id", "quantity"].forEach((id) => setFieldInvalid($(id), false));
    if (values.customerName.length < 2 || values.customerName.length > 80) {
      setFieldInvalid($("customer_name"), true);
      return { message: "نام و نام خانوادگی را بین ۲ تا ۸۰ نویسه وارد کنید.", field: $("customer_name") };
    }
    if (!/^09\d{9}$/.test(values.phone)) {
      setFieldInvalid($("phone"), true);
      return { message: "شماره موبایل باید ۱۱ رقم باشد و با ۰۹ شروع شود.", field: $("phone") };
    }
    if (!state.products.some((p) => p.id === values.productId && p.stock > 0)) {
      setFieldInvalid($("product_id"), true);
      return { message: "یک محصول موجود از فهرست انتخاب کنید.", field: $("product_id") };
    }
    if (!Number.isInteger(values.quantity) || values.quantity < 1 || values.quantity > 10) {
      setFieldInvalid($("quantity"), true);
      return { message: "تعداد سفارش باید بین ۱ تا ۱۰ باشد.", field: $("quantity") };
    }
    return null;
  }

  function setSubmitting(isSubmitting) {
    const button = $("submit-btn");
    button.disabled = isSubmitting;
    button.textContent = isSubmitting ? "در حال ثبت سفارش…" : "ثبت سفارش";
  }

  async function handleSubmit(event) {
    event.preventDefault();
    clearFormError();
    const values = readForm();
    const problem = validateForm(values);
    if (problem) {
      showFormError(problem.message, problem.field);
      return;
    }
    const signature = JSON.stringify([values.customerName, values.phone, values.productId, values.quantity]);
    if (!state.pendingKey || state.pendingSignature !== signature) {
      state.pendingKey = newIdempotencyKey();
      state.pendingSignature = signature;
    }
    setSubmitting(true);
    try {
      const data = await api("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          customer_name: values.customerName,
          phone: values.phone,
          product_id: values.productId,
          quantity: values.quantity,
          idempotency_key: state.pendingKey,
        }),
      });
      state.pendingKey = null;
      state.pendingSignature = "";
      state.lastOrder = data.order;
      state.lastPhone = values.phone;
      showOrder(data.order);
      await loadProducts();
    } catch (error) {
      if (error.code === "insufficient_stock") await loadProducts();
      showFormError(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  function showOrder(order) {
    const panel = $("order-result");
    panel.hidden = false;
    $("result-title").textContent = "سفارش ثبت شد";
    $("order-id").textContent = "#" + formatNumber(order.id);
    $("order-summary").textContent = `${order.product_name} × ${formatNumber(order.quantity)}`;
    $("order-total").textContent = formatPrice(order.total);
    const status = $("order-status");
    status.textContent = "در انتظار آماده‌سازی";
    status.classList.remove("is-cancelled");
    const cancelButton = $("cancel-btn");
    cancelButton.hidden = false;
    cancelButton.disabled = false;
    cancelButton.textContent = "لغو سفارش";
    $("cancel-note").hidden = true;
    $("result-title").focus({ preventScroll: false });
  }

  async function handleCancel() {
    if (!state.lastOrder) return;
    const button = $("cancel-btn");
    button.disabled = true;
    button.textContent = "در حال لغو سفارش…";
    try {
      const data = await api(`/api/orders/${state.lastOrder.id}/cancel`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phone: state.lastPhone }),
      });
      const order = data.order;
      const status = $("order-status");
      status.textContent = "لغو شد";
      status.classList.add("is-cancelled");
      button.hidden = true;
      const note = $("cancel-note");
      note.textContent = "سفارش لغو شد و موجودی محصول به منو برگشت.";
      note.hidden = false;
      await loadProducts();
    } catch (error) {
      button.disabled = false;
      button.textContent = "لغو سفارش";
      const note = $("cancel-note");
      note.textContent = `لغو سفارش انجام نشد: ${error.message}`;
      note.hidden = false;
    }
  }

  function init() {
    $("order-form-el").addEventListener("submit", handleSubmit);
    $("cancel-btn").addEventListener("click", handleCancel);
    $("product_id").addEventListener("change", (event) => {
      state.selectedId = Number(event.target.value || 0) || null;
      renderProducts();
      clearFormError();
    });
    ["customer_name", "phone", "quantity"].forEach((id) => {
      $(id).addEventListener("input", () => {
        setFieldInvalid($(id), false);
        if (!$("form-error").hidden) clearFormError();
      });
    });
    loadProducts();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
