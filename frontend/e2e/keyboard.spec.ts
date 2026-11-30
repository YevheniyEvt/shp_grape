import { expect, test } from "@playwright/test";

/**
 * Keyboard-only use of the interactive widgets (stage 7 accessibility): the photo lightbox
 * on a variety page and the mobile menu. The UI is in Ukrainian (demo data from `just seed`).
 */
test("the photo lightbox works from the keyboard", async ({ page }) => {
  await page.goto("/catalog/rankovyi-ametyst");

  const opener = page.getByRole("button", { name: /^Відкрити фото 1 з \d+$/ });
  await opener.focus();
  await page.keyboard.press("Enter");

  const lightbox = page.locator(".yarl__root");
  await expect(lightbox).toBeVisible();
  await expect(lightbox.locator(".yarl__slide_current img")).toBeVisible();

  // Arrows switch photos, Escape closes the lightbox.
  const firstSrc = await lightbox.locator(".yarl__slide_current img").getAttribute("src");
  await page.keyboard.press("ArrowRight");
  await expect(lightbox.locator(".yarl__slide_current img")).not.toHaveAttribute(
    "src",
    firstSrc ?? "",
  );
  await page.keyboard.press("Escape");
  await expect(lightbox).toBeHidden();
});

test("the mobile menu opens, traps focus and closes from the keyboard", async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, "The menu button is shown on small screens only.");
  await page.goto("/");

  const trigger = page.getByRole("button", { name: "Відкрити меню" });
  await trigger.focus();
  await page.keyboard.press("Enter");

  const menu = page.getByRole("dialog");
  await expect(menu).toBeVisible();
  await expect(menu.getByRole("navigation", { name: "Головне меню" })).toBeVisible();

  // Tab keeps the focus inside the open dialog.
  for (let i = 0; i < 15; i++) await page.keyboard.press("Tab");
  expect(await menu.evaluate((node) => node.contains(document.activeElement))).toBe(true);

  // Escape closes it and returns the focus to the button.
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
});
