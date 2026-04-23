const productsGrid = document.getElementById("products-grid");
const productsStatus = document.getElementById("products-status");
const cartItemsNode = document.getElementById("cart-items");
const cartEmptyNode = document.getElementById("cart-empty");
const cartSubtotalNode = document.getElementById("cart-subtotal");
const checkoutStatus = document.getElementById("checkout-status");
const orderIdInput = document.getElementById("order-id");
const productTemplate = document.getElementById("product-card-template");
const cartItemTemplate = document.getElementById("cart-item-template");

let products = [];
const cart = new Map();

function moneyFromCents(cents) {
  return `${(cents / 100).toFixed(2).replace(".", ",")} $`;
}

function setStatus(node, message, type) {
  node.textContent = message || "";
  node.classList.remove("success", "error");
  if (type) node.classList.add(type);
}

function getSubtotalCents() {
  let subtotal = 0;
  for (const [productId, quantity] of cart.entries()) {
    const product = products.find((entry) => entry.id === productId);
    if (!product) continue;
    subtotal += Math.round((Number(product.price) || 0) * 100) * quantity;
  }
  return subtotal;
}

function renderCart() {
  cartItemsNode.innerHTML = "";
  const ids = Array.from(cart.keys());
  cartEmptyNode.style.display = ids.length ? "none" : "block";

  for (const productId of ids) {
    const product = products.find((entry) => entry.id === productId);
    if (!product) continue;
    const quantity = cart.get(productId);
    const node = cartItemTemplate.content.firstElementChild.cloneNode(true);
    node.querySelector(".cart-item-name").textContent = product.name;
    node.querySelector(".cart-item-price").textContent = moneyFromCents(Math.round(product.price * 100) * quantity);
    node.querySelector(".cart-item-qty").textContent = quantity;

    node.querySelector(".minus").addEventListener("click", () => {
      const nextValue = quantity - 1;
      if (nextValue <= 0) cart.delete(productId);
      else cart.set(productId, nextValue);
      renderCart();
    });

    node.querySelector(".plus").addEventListener("click", () => {
      cart.set(productId, quantity + 1);
      renderCart();
    });

    node.querySelector(".remove").addEventListener("click", () => {
      cart.delete(productId);
      renderCart();
    });

    cartItemsNode.appendChild(node);
  }

  cartSubtotalNode.textContent = moneyFromCents(getSubtotalCents());
}

function addToCart(product, qty) {
  const current = cart.get(product.id) || 0;
  cart.set(product.id, current + qty);
  renderCart();
}

function renderProducts() {
  productsGrid.innerHTML = "";
  for (const product of products) {
    const node = productTemplate.content.firstElementChild.cloneNode(true);
    const firstLetter = (product.name || "?").trim().charAt(0).toUpperCase();
    node.querySelector(".product-image").textContent = firstLetter;
    node.querySelector(".product-name").textContent = product.name;
    node.querySelector(".product-price").textContent = moneyFromCents(Math.round((Number(product.price) || 0) * 100));
    node.querySelector(".product-description").textContent = product.description || "";

    const stockNode = node.querySelector(".stock-status");
    const qtyInput = node.querySelector(".qty-input");
    const addButton = node.querySelector(".add-to-cart");

    if (!product.in_stock) {
      stockNode.textContent = "Rupture de stock";
      stockNode.classList.add("error");
      addButton.disabled = true;
      qtyInput.disabled = true;
    } else {
      stockNode.textContent = "";
      addButton.addEventListener("click", () => {
        const qty = Number.parseInt(qtyInput.value, 10);
        addToCart(product, Number.isInteger(qty) && qty > 0 ? qty : 1);
        setStatus(productsStatus, `Ajoute au panier : ${product.name}`, "success");
      });
    }

    productsGrid.appendChild(node);
  }
}

async function loadProducts() {
  setStatus(productsStatus, "Chargement du catalogue...");
  try {
    const response = await fetch("/");
    const data = await response.json();
    products = Array.isArray(data.products) ? data.products : [];
    renderProducts();
    setStatus(productsStatus, `${products.length} produit(s) affiche(s).`, "success");
  } catch (error) {
    setStatus(productsStatus, `Erreur reseau: ${error.message}`, "error");
  }
}

async function checkout() {
  if (!cart.size) {
    setStatus(checkoutStatus, "Ajoutez au moins un produit avant de commander.", "error");
    return;
  }
  setStatus(checkoutStatus, "Creation de la commande...");

  const payload = {
    products: Array.from(cart.entries()).map(([id, quantity]) => ({ id, quantity })),
  };

  try {
    const response = await fetch("/order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    let createdOrderId = "";
    try {
      const data = await response.json();
      if (data && data.order && data.order.id) createdOrderId = String(data.order.id);
    } catch (_error) {
      createdOrderId = "";
    }

    if (response.ok && createdOrderId) {
      orderIdInput.value = createdOrderId;
      setStatus(checkoutStatus, `Commande creee (id: ${createdOrderId}). Redirection...`, "success");
      window.location.href = `/ui/order/${createdOrderId}`;
      return;
    }

    setStatus(checkoutStatus, `Echec (${response.status}).`, "error");
  } catch (error) {
    setStatus(checkoutStatus, `Erreur reseau: ${error.message}`, "error");
  }
}

document.getElementById("load-products").addEventListener("click", loadProducts);
document.getElementById("checkout-button").addEventListener("click", checkout);
document.getElementById("open-order-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const orderId = orderIdInput.value.trim();
  if (!orderId) {
    orderIdInput.focus();
    return;
  }
  window.location.href = `/ui/order/${orderId}`;
});

renderCart();
loadProducts();
