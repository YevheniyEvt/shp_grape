"use client";

import { GlobeIcon, MenuIcon } from "lucide-react";
import dynamic from "next/dynamic";
import { useState, type ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/i18n/client";

import type { LanguageSwitcher } from "./language-switcher";
import type { MobileMenu } from "./mobile-menu";

/*
 * The burger menu (Radix Dialog) and the language dropdown are needed only after a click, yet
 * their code is a large part of every page. These buttons look the same but load the real
 * component on hover or focus and swap it in, already open, on click.
 */

const loadMobileMenu = () => import("./mobile-menu");
const loadLanguageSwitcher = () => import("./language-switcher");

function MenuButton(props: ComponentProps<typeof Button>) {
  const { t } = useT();
  return (
    <Button
      variant="ghost"
      size="icon"
      className="lg:hidden"
      aria-label={t("Open menu")}
      {...props}
    >
      <MenuIcon aria-hidden="true" />
    </Button>
  );
}

function GlobeButton(props: ComponentProps<typeof Button>) {
  const { t, locale } = useT();
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={t("Change language")}
      className="gap-1.5"
      {...props}
    >
      <GlobeIcon aria-hidden="true" />
      <span className="uppercase">{locale}</span>
    </Button>
  );
}

const LoadedMobileMenu = dynamic(() => loadMobileMenu().then((m) => m.MobileMenu), {
  ssr: false,
  loading: () => <MenuButton disabled />,
});

const LoadedLanguageSwitcher = dynamic(
  () => loadLanguageSwitcher().then((m) => m.LanguageSwitcher),
  { ssr: false, loading: () => <GlobeButton disabled /> },
);

export function DeferredMobileMenu(props: ComponentProps<typeof MobileMenu>) {
  const [active, setActive] = useState(false);
  if (active) return <LoadedMobileMenu {...props} defaultOpen />;
  return (
    <MenuButton
      onPointerEnter={() => void loadMobileMenu()}
      onFocus={() => void loadMobileMenu()}
      onClick={() => setActive(true)}
    />
  );
}

export function DeferredLanguageSwitcher(props: ComponentProps<typeof LanguageSwitcher>) {
  const [active, setActive] = useState(false);
  if (active) return <LoadedLanguageSwitcher {...props} defaultOpen />;
  return (
    <GlobeButton
      onPointerEnter={() => void loadLanguageSwitcher()}
      onFocus={() => void loadLanguageSwitcher()}
      onClick={() => setActive(true)}
    />
  );
}
