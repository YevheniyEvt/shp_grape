"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { BellIcon, Loader2Icon } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";

import {
  FormAlert,
  FormField,
  fieldProps,
  Honeypot,
  useSubmitErrorMessage,
} from "@/components/forms/form-parts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n/client";
import { sendNotifyRequest } from "@/lib/api/orders";
import { notifySchema, type NotifyValues } from "@/lib/form-schemas";
import type { ProductKind } from "@/lib/products";

/** "Tell me when it is back": an email the site writes to once the product is in stock. */
export function NotifyForm({ slug, kind }: { slug: string; kind: ProductKind }) {
  const { t, locale } = useT();
  const errorMessage = useSubmitErrorMessage();
  const [sent, setSent] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<NotifyValues>({
    resolver: zodResolver(notifySchema(t)),
    defaultValues: { email: "", website: "" },
  });

  if (sent) {
    return (
      <p role="status" className="text-sm font-medium text-primary">
        {t("Done! We will email you once it is back in stock.")}
      </p>
    );
  }

  const onSubmit = async (values: NotifyValues) => {
    setSubmitError(null);
    const error = await sendNotifyRequest({ ...values, variety: slug, kind }, locale);
    if (!error) {
      setSent(true);
      return;
    }
    if (error.kind === "validation" && error.fields.email) {
      setError("email", { message: error.fields.email });
    }
    setSubmitError(errorMessage(error));
  };

  const id = `notify-${kind}`;
  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="relative grid gap-3 print:hidden">
      <FormField
        id={id}
        label={t("Tell me when it is back in stock")}
        error={errors.email?.message}
      >
        <div className="flex flex-wrap gap-2">
          <Input
            {...fieldProps(id, errors.email?.message)}
            type="email"
            autoComplete="email"
            placeholder={t("Your email")}
            className="min-w-0 flex-1"
            {...register("email")}
          />
          <Button type="submit" variant="outline" disabled={isSubmitting}>
            {isSubmitting ? (
              <Loader2Icon className="animate-spin" aria-hidden="true" />
            ) : (
              <BellIcon aria-hidden="true" />
            )}
            {t("Notify me")}
          </Button>
        </div>
      </FormField>
      <Honeypot registration={register("website")} />
      {submitError && <FormAlert>{submitError}</FormAlert>}
    </form>
  );
}
