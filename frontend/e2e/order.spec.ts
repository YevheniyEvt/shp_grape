import { expect, test } from "@playwright/test";

/**
 * The main customer path on the demo data (`just seed`): three items from the catalog and a
 * variety page, the cart, the checkout and the confirmation. The UI is in Ukrainian.
 */
test("orders three items from the catalog", async ({ page }) => {
  await page.goto("/catalog");

  // Two cuttings from catalog cards.
  for (const name of ["Ранковий Аметист", "Білий Туман"]) {
    const card = page.getByRole("article").filter({ has: page.getByRole("link", { name }) });
    await card.getByRole("button", { name: "У кошик" }).click();
    await expect(page.getByText("Додано до кошика").first()).toBeVisible();
  }
  await expect(page.getByTestId("cart-count")).toHaveText("2");

  // Two saplings from the variety page (the demo has 15, so the test can run many times;
  // `just seed-reset` restores the stock).
  await page.goto("/catalog/bilyi-tuman");
  // The price block, not the cards of similar varieties further down.
  const offers = page.getByRole("radiogroup", { name: "Тип товару" }).locator("..");
  await offers.getByRole("radio", { name: /Саджанець/ }).click();
  await offers.getByRole("button", { name: "Збільшити кількість" }).click();
  await offers.getByRole("button", { name: "У кошик" }).click();
  await expect(page.getByTestId("cart-count")).toHaveText("4");

  // The cart lists three lines: 30 + 20 + 2 × 90 = 230 ₴.
  await page.goto("/cart");
  await expect(page.getByRole("main").getByRole("listitem")).toHaveCount(3);
  await expect(page.getByTestId("cart-total")).toHaveText(/230/);
  await page.getByRole("link", { name: "Оформити замовлення" }).click();

  // Checkout: name, phone (the mask adds +380) and the preferred contact.
  await expect(page).toHaveURL(/\/checkout$/);
  await page.getByLabel(/Прізвище, ім'я, по батькові/).fill("Тест Автоматичний");
  await page.getByRole("textbox", { name: /^Телефон/ }).pressSequentially("0501234567");
  await expect(page.getByRole("textbox", { name: /^Телефон/ })).toHaveValue("+380 (50) 123-45-67");
  await page.getByLabel("Viber").check();
  await page.getByRole("button", { name: /Підтвердити замовлення/ }).click();

  // Confirmation with the order number; the cart is empty again.
  await expect(page).toHaveURL(/\/order\/success\/\d{6}-\d{4}$/);
  await expect(page.getByRole("heading", { name: "Дякуємо за замовлення!" })).toBeVisible();
  await expect(page.getByTestId("order-number")).toHaveText(/^\d{6}-\d{4}$/);
  await expect(page.getByTestId("cart-count")).toHaveCount(0);
});

test("old site URLs redirect and unknown pages answer 404", async ({ request }) => {
  const old = await request.get("/catalog/view/rankovyi-ametyst", { maxRedirects: 0 });
  expect(old.status()).toBe(301);
  expect(old.headers().location).toMatch(/\/catalog\/rankovyi-ametyst$/);

  expect((await request.get("/catalog/no-such-variety")).status()).toBe(404);
  expect((await request.get("/catalog/rankovyi-ametyst")).status()).toBe(200);
});
