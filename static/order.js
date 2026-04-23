const orderIdDataNode = document.getElementById("order-id-data");
const orderId = orderIdDataNode ? JSON.parse(orderIdDataNode.textContent) : null;
const orderOutput = document.getElementById("order-output");
const customerOutput = document.getElementById("customer-output");
const paymentOutput = document.getElementById("payment-output");
const orderStatus = document.getElementById("order-status");
const customerStatus = document.getElementById("customer-status");
const paymentStatus = document.getElementById("payment-status");
const summaryNode = document.getElementById("order-summary");
let paymentPollTimer = null;

function setStatus(node, message, type) {
  node.textContent = message || "";
  node.classList.remove("success", "error");
  if (type) node.classList.add(type);
}

function money(value) {
  const n = Number(value) || 0;
  return `${n.toFixed(2).replace(".", ",")} $`;
}

function renderSummary(order) {
  const products = Array.isArray(order.products) ? order.products : [];
  const shipping = order.shipping_information || {};
  const transaction = order.transaction || {};
  const isPaid = Boolean(order.paid);
  const paymentLabel = order.paid
    ? "Payee"
    : transaction.success === false
      ? "Paiement refuse"
      : "En attente de paiement";

  const itemsHtml = products.length
    ? `<ul>${products.map((product) => `<li>Produit #${product.id} x ${product.quantity}</li>`).join("")}</ul>`
    : "<p class=\"muted\">Aucun article.</p>";

  summaryNode.classList.toggle("order-summary-paid", isPaid);
  const paidMessage = isPaid
    ? "<p class=\"payment-thank-you\">Merci d'avoir finalise votre paiement.</p>"
    : "";

  summaryNode.innerHTML = `
    ${paidMessage}
    <h4>Commande no ${order.id}</h4>
    <p><span class="badge ${isPaid ? "badge-paid" : "badge-pending"}">${paymentLabel}</span></p>
    <h5>Articles</h5>
    ${itemsHtml}
    <div class="totals">
      <p><span>Livraison</span> <strong>${shipping.address ? `${shipping.address}, ${shipping.city || ""}` : "Non renseignee"}</strong></p>
      <p><span>Sous-total produits</span> <strong>${money(order.total_price / 100)}</strong></p>
      <p><span>Livraison</span> <strong>${money(order.shipping_price / 100)}</strong></p>
      <p><span>Total avec taxes (API)</span> <strong>${money(order.total_price_tax)}</strong></p>
    </div>
  `;
}

function getCustomerPayload() {
  return {
    order: {
      email: document.getElementById("customer-email").value.trim(),
      shipping_information: {
        country: document.getElementById("customer-country").value.trim(),
        address: document.getElementById("customer-address").value.trim(),
        postal_code: document.getElementById("customer-postal").value.trim(),
        city: document.getElementById("customer-city").value.trim(),
        province: document.getElementById("customer-province").value.trim(),
      },
    },
  };
}

function getPaymentPayload() {
  return {
    credit_card: {
      name: document.getElementById("card-name").value.trim(),
      number: document.getElementById("card-number").value.trim(),
      expiration_year: Number.parseInt(document.getElementById("card-exp-year").value, 10),
      expiration_month: Number.parseInt(document.getElementById("card-exp-month").value, 10),
      cvv: document.getElementById("card-cvv").value.trim(),
    },
  };
}

function fillCustomerForm(order) {
  const shipping = order.shipping_information || {};
  document.getElementById("customer-email").value = order.email || "";
  document.getElementById("customer-country").value = shipping.country || "Canada";
  document.getElementById("customer-address").value = shipping.address || "";
  document.getElementById("customer-postal").value = shipping.postal_code || "";
  document.getElementById("customer-city").value = shipping.city || "";
  document.getElementById("customer-province").value = shipping.province || "QC";
}

async function requestOrderUpdate(payload, outputNode, statusNode, successText) {
  outputNode.textContent = "Envoi...";
  setStatus(statusNode, "Traitement en cours...");
  try {
    const response = await fetch(`/order/${orderId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (response.status === 202) {
      outputNode.textContent = "202 Accepted";
      setStatus(statusNode, `${successText} (202).`, "success");
      startPaymentPolling();
      return;
    }

    let body = null;
    try {
      body = await response.json();
    } catch (_error) {
      body = await response.text();
    }
    outputNode.textContent = JSON.stringify(body, null, 2);

    if (response.ok) {
      setStatus(statusNode, successText, "success");
    } else if (response.status === 409) {
      setStatus(statusNode, "Action refusee : paiement deja en cours.", "error");
    } else {
      setStatus(statusNode, `Echec (${response.status}).`, "error");
    }
  } catch (error) {
    outputNode.textContent = `Erreur reseau: ${error.message}`;
    setStatus(statusNode, "Erreur reseau.", "error");
  }
}

function stopPaymentPolling() {
  if (paymentPollTimer) {
    clearTimeout(paymentPollTimer);
    paymentPollTimer = null;
  }
}

function startPaymentPolling() {
  stopPaymentPolling();
  const poll = async () => {
    const state = await refreshOrder();
    if (state === "pending") {
      paymentPollTimer = setTimeout(poll, 1500);
    } else {
      stopPaymentPolling();
    }
  };
  paymentPollTimer = setTimeout(poll, 1500);
}

async function refreshOrder() {
  orderOutput.textContent = "Chargement...";
  setStatus(orderStatus, "Actualisation en cours...");

  try {
    const response = await fetch(`/order/${orderId}`);

    if (response.status === 202) {
      summaryNode.innerHTML = "<p class=\"muted\">Paiement en cours de traitement...</p>";
      orderOutput.textContent = "202 Accepted";
      setStatus(orderStatus, "Paiement en cours.", "success");
      setStatus(paymentStatus, "Paiement en cours de traitement...", "success");
      return "pending";
    }

    if (response.status === 404) {
      orderOutput.textContent = "404 Not Found";
      setStatus(orderStatus, "Commande introuvable.", "error");
      return;
    }

    const data = await response.json();
    orderOutput.textContent = JSON.stringify(data, null, 2);
    if (data && data.order) {
      renderSummary(data.order);
      fillCustomerForm(data.order);
      if (data.order.paid) {
        setStatus(orderStatus, "Merci d'avoir finalise votre paiement.", "error");
        setStatus(paymentStatus, "Paiement finalise.", "success");
        stopPaymentPolling();
      } else {
        setStatus(orderStatus, "Recapitulatif a jour.", "success");
      }
    }
    return "done";
  } catch (error) {
    orderOutput.textContent = `Erreur reseau: ${error.message}`;
    summaryNode.innerHTML = "<p class=\"muted\">Impossible de charger la commande.</p>";
    setStatus(orderStatus, "Echec d'actualisation.", "error");
    return "error";
  }
}

document.getElementById("refresh-order").addEventListener("click", refreshOrder);

document.getElementById("customer-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  await requestOrderUpdate(getCustomerPayload(), customerOutput, customerStatus, "Livraison enregistree.");
  await refreshOrder();
});

document.getElementById("payment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  await requestOrderUpdate(getPaymentPayload(), paymentOutput, paymentStatus, "Paiement accepte pour traitement");
  await refreshOrder();
});

refreshOrder();
