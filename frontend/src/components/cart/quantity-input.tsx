"use client";

import { MinusIcon, PlusIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useT } from "@/i18n/client";
import { clampQuantity, MAX_QUANTITY } from "@/lib/cart/cart";

/** `− [n] +` quantity control, limited to 1…`max` (at most MAX_QUANTITY, e.g. what is left). */
export function QuantityInput({
  value,
  onChange,
  label,
  max = MAX_QUANTITY,
}: {
  value: number;
  onChange: (value: number) => void;
  label?: string;
  max?: number;
}) {
  const { t } = useT();
  const limit = Math.max(1, Math.min(max, MAX_QUANTITY));
  const clamp = (next: number) => Math.min(limit, clampQuantity(next));
  return (
    <div className="flex items-center rounded-lg border bg-card">
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("Decrease quantity")}
        onClick={() => onChange(clamp(value - 1))}
        disabled={value <= 1}
      >
        <MinusIcon aria-hidden="true" />
      </Button>
      <input
        type="number"
        inputMode="numeric"
        min={1}
        max={limit}
        value={value}
        onChange={(event) => onChange(clamp(Number(event.target.value)))}
        aria-label={label ?? t("Quantity")}
        className="w-12 [appearance:textfield] bg-transparent text-center font-medium tabular-nums outline-none [&::-webkit-inner-spin-button]:appearance-none"
      />
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("Increase quantity")}
        onClick={() => onChange(clamp(value + 1))}
        disabled={value >= limit}
      >
        <PlusIcon aria-hidden="true" />
      </Button>
    </div>
  );
}
