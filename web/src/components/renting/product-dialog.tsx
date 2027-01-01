"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useUploads } from "@/components/actions/use-uploads";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, Input, Select, TextArea } from "@/components/ui/field";
import { linesOf } from "@/lib/lists";
import { toField, toPaise } from "@/lib/money";
import { RATES, USUAL_RATE } from "@/lib/shelf";
import { type Inside, KitEditor, useAlone } from "./kit-editor";
import { type Picture, ShopPhotosField } from "./shop-photos-field";

type Product = Schemas["Product"];
type Rate = (typeof RATES)[number]["percent"];
type Props = { open: boolean; product?: Product | null; isKit?: boolean; onClose: () => void };

/** A product has items of its own. A kit is put together from other products. */
export function ProductDialog({ open, product, isKit = false, onClose }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      title={product ? `Change ${product.name}` : isKit ? "Add a kit" : "Add a product"}
      description={
        isKit
          ? "One price for several things. You put them together when someone rents the kit, so nothing has to wait for it on the shelf."
          : product
            ? undefined
            : "Afterwards you choose which items belong to it."
      }
    >
      <ProductForm product={product ?? null} isKit={isKit} onClose={onClose} />
    </Dialog>
  );
}

type FormProps = { product: Product | null; isKit: boolean; onClose: () => void };

function ProductForm({ product, isKit, onClose }: FormProps) {
  const { data: categories = [] } = useQuery(queries.categories());
  const [wrong, setWrong] = useState<Record<string, string>>({});
  const [contents, setContents] = useState<Inside[]>(product?.contents ?? []);
  const [rate, setRate] = useState<number | null>(product?.gst_percent ?? null);
  const [pictures, setPictures] = useState<Picture[]>(product?.photos ?? []);
  const upload = useUploads();
  const alone = useAlone(contents);
  const save = useChange({
    run: async (details: Schemas["ProductRequest"]) => {
      const photo_ids = await Promise.all(
        pictures.map((one) => (one instanceof File ? upload(one) : one.id)),
      );
      const body = { ...details, photo_ids };
      return unwrap(
        product
          ? api.PATCH("/api/v1/products/{id}/", { params: { path: { id: product.id } }, body })
          : api.POST("/api/v1/products/", { body }),
      );
    },
    success: ({ name }) => (product ? `Changed ${name}.` : `Added ${name}.`),
    onDone: onClose,
  });

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    const daily = toPaise(read("daily_price"));
    const weekly = read("weekly_price") ? toPaise(read("weekly_price")) : null;
    const deposit = toPaise(read("deposit") || "0");
    const worth = read("worth") ? toPaise(read("worth")) : null;
    const problems = {
      ...(daily === null ? { daily_price: "Enter an amount, such as 1500." } : {}),
      ...(read("weekly_price") && weekly === null
        ? { weekly_price: "Enter an amount, or leave it empty." }
        : {}),
      ...(deposit === null ? { deposit: "Enter an amount, or leave it empty." } : {}),
      ...(read("worth") && worth === null ? { worth: "Enter an amount, or leave it empty." } : {}),
      ...(isKit && contents.length === 0 ? { contents: "Add at least one thing." } : {}),
    };
    setWrong(problems);
    if (daily !== null && deposit !== null && Object.keys(problems).length === 0) {
      save.mutate({
        name: read("name"),
        category: read("category"),
        description: read("description"),
        daily_price: daily,
        weekly_price: weekly,
        deposit,
        gst_percent: Number(read("gst_percent")) as Rate,
        is_published: form.get("is_published") === "on",
        // What's in a kit has its own batteries and its own price.
        ...(isKit
          ? { contents: contents.map(({ product, quantity }) => ({ product, quantity })) }
          : { parts: linesOf(read("parts")), worth }),
      });
    }
  };
  const problems = { ...(save.error instanceof ApiError ? save.error.fields : {}), ...wrong };

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field label="Name" error={problems.name}>
        {(control) => (
          <Input
            {...control}
            name="name"
            required
            maxLength={120}
            defaultValue={product?.name}
            placeholder={isKit ? "Interview kit" : "Sony FX3"}
          />
        )}
      </Field>
      <Field label="Category" error={problems.category}>
        {(control) => (
          // The categories can arrive after the form. Without the key, it would keep its first one.
          <Select
            key={categories.length}
            {...control}
            name="category"
            required
            defaultValue={product?.category}
          >
            {categories.map(({ slug, name }) => (
              <option key={slug} value={slug}>
                {name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {isKit && (
        <KitEditor
          contents={contents}
          onChange={setContents}
          except={product?.slug}
          error={problems.contents}
        />
      )}
      <div className="grid gap-5 sm:grid-cols-3">
        <Field
          label="₹ a day"
          hint={contents.length > 0 ? `${alone.price} one by one` : undefined}
          error={problems.daily_price}
        >
          {(control) => (
            <Input
              {...control}
              name="daily_price"
              required
              inputMode="decimal"
              defaultValue={toField(product?.daily_price ?? null)}
            />
          )}
        </Field>
        <Field label="₹ a week" error={problems.weekly_price}>
          {(control) => (
            <Input
              {...control}
              name="weekly_price"
              inputMode="decimal"
              defaultValue={toField(product?.weekly_price ?? null)}
            />
          )}
        </Field>
        <Field label="₹ deposit" error={problems.deposit}>
          {(control) => (
            <Input
              {...control}
              name="deposit"
              inputMode="decimal"
              defaultValue={toField(product?.deposit ?? null)}
            />
          )}
        </Field>
      </div>
      {!isKit && (
        <div className="grid gap-5 sm:grid-cols-[2fr_1fr]">
          <Field
            label="What belongs to it"
            hint="One on each line. You tick these off when it leaves and when it comes back."
            error={problems.parts}
          >
            {(control) => (
              <TextArea
                {...control}
                name="parts"
                rows={4}
                defaultValue={product?.parts.join("\n")}
                placeholder={"Battery\nCharger\nBody cap"}
              />
            )}
          </Field>
          <Field label="₹ for a new one" hint="For the agreement." error={problems.worth}>
            {(control) => (
              <Input
                {...control}
                name="worth"
                inputMode="decimal"
                defaultValue={toField(product?.worth ?? null)}
              />
            )}
          </Field>
        </div>
      )}
      <Field
        label="GST"
        hint={
          isKit
            ? "Things for one price usually have the highest rate of all of them. Ask your accountant."
            : "Renting something out has the same rate as selling it."
        }
        error={problems.gst_percent}
      >
        {(control) => (
          <Select
            {...control}
            name="gst_percent"
            value={rate ?? alone.rate ?? USUAL_RATE}
            onChange={(event) => setRate(Number(event.target.value))}
            className="sm:max-w-64"
          >
            {RATES.map(({ percent, name }) => (
              <option key={percent} value={percent}>
                {name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <ShopPhotosField pictures={pictures} onChange={setPictures} />
      <Field label="Description" hint="What it's good for.">
        {(control) => (
          <TextArea
            {...control}
            name="description"
            maxLength={4000}
            defaultValue={product?.description}
          />
        )}
      </Field>
      <Checkbox
        name="is_published"
        defaultChecked={product?.is_published ?? true}
        label="Customers can see and rent it"
      />
      <FormError>
        {save.isError && Object.keys(problems).length === 0 && messageOf(save.error)}
      </FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={save.isPending}>
          {product ? "Save" : "Add it"}
        </Button>
      </DialogButtons>
    </form>
  );
}
