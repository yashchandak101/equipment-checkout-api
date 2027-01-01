"use client";

import { useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { queries, type Schemas } from "@/api/queries";
import { ItemsDialog } from "@/components/renting/items-dialog";
import { PapersDialog } from "@/components/renting/papers-dialog";
import { ProductDialog } from "@/components/renting/product-dialog";
import { ShopDialog } from "@/components/renting/shop-dialog";
import { useHere } from "@/components/shell/context";
import { Button, buttonClass } from "@/components/ui/button";
import { cell, headCell, Nothing, PageHeader } from "@/components/ui/page";
import { insideText } from "@/lib/kits";
import { rupees } from "@/lib/money";

type Product = Schemas["Product"];

export function ShopScreen() {
  const { can } = useHere();
  const { data: shop } = useSuspenseQuery(queries.shop());
  const { data: products } = useSuspenseQuery({
    ...queries.products(),
    // A worker makes the smaller copies, which takes a second or two.
    refetchInterval: ({ state }) => (state.data?.some(hasNewPhoto) ? 2000 : false),
  });
  const { data: shelf } = useSuspenseQuery(queries.shelf());
  const waiting = shelf.things.length + shelf.more;
  // That's the next step once there's something in it.
  const canOpen = !shop.is_open && products.length > 0 && can("manage_company");
  const [adding, setAdding] = useState<"product" | "kit" | null>(null);
  const [editing, setEditing] = useState<Product | null>(null);
  const [assigning, setAssigning] = useState<Product | null>(null);
  const [shopDialog, setShopDialog] = useState<"settings" | "opening" | null>(null);
  const [isChangingPapers, setIsChangingPapers] = useState(false);

  return (
    <>
      <PageHeader
        title={shop.is_open ? "Your shop is open" : "Your shop is closed"}
        lead={
          shop.is_open
            ? "Customers rent the same items that your colleagues use. Nobody can take what's booked."
            : "Add what you want to rent out, and then open it for customers."
        }
        actions={
          <>
            {shop.is_open && (
              <Link href={`/shop/${shop.slug}`} className={buttonClass()}>
                Visit the shop
              </Link>
            )}
            {can("manage_company") && (
              <>
                <Button onClick={() => setIsChangingPapers(true)}>Agreement and ID</Button>
                <Button onClick={() => setShopDialog("settings")}>Shop settings</Button>
              </>
            )}
            {products.length > 1 && <Button onClick={() => setAdding("kit")}>Add a kit</Button>}
            <Button look={canOpen ? "plain" : "main"} onClick={() => setAdding("product")}>
              Add a product
            </Button>
            {canOpen && (
              <Button look="main" onClick={() => setShopDialog("opening")}>
                Open the shop
              </Button>
            )}
          </>
        }
      />
      {products.length === 0 ? (
        <Nothing
          action={
            waiting > 0 && (
              <Link href="/new-products" className={buttonClass("main")}>
                Set prices for what you have
              </Link>
            )
          }
        >
          A product is something that customers can rent, such as "Sony FX3". It can stand for one
          item or for many that are the same.
        </Nothing>
      ) : (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Product</th>
              <th className={headCell}>A day</th>
              <th className={`${headCell} max-md:hidden`}>A week</th>
              <th className={`${headCell} max-sm:hidden`}>Deposit</th>
              <th className={headCell}>Items</th>
              <th className={headCell}>
                <span className="sr-only">Change</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {products.map((product) => (
              <tr key={product.id} className="border-t border-rule">
                <td className={cell}>
                  <span className="flex items-center gap-3">
                    <Thumbnail photo={product.photos[0]} />
                    <span>
                      <span className="font-semibold">{product.name}</span>
                      {!product.is_published && <span className="block text-soft">Hidden</span>}
                    </span>
                  </span>
                </td>
                <td className={`${cell} figures`}>{rupees(product.daily_price)}</td>
                <td className={`${cell} figures max-md:hidden`}>
                  {product.weekly_price ? rupees(product.weekly_price) : ""}
                </td>
                <td className={`${cell} figures max-sm:hidden`}>{rupees(product.deposit)}</td>
                <td className={cell}>
                  {product.contents.length > 0 ? (
                    <span className="block max-w-72">{insideText(product.contents)}</span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setAssigning(product)}
                      className="cursor-pointer text-left underline underline-offset-3"
                    >
                      {product.items.length === 0
                        ? "Choose items"
                        : countText(product.items.length)}
                      <span className="sr-only"> of {product.name}</span>
                    </button>
                  )}
                </td>
                <td className={`${cell} text-right`}>
                  <Button size="small" onClick={() => setEditing(product)}>
                    Change<span className="sr-only"> {product.name}</span>
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {products.length > 0 && waiting > 0 && (
        <p className="border-t border-rule pt-4 text-soft">
          {waiting === 1 ? "One other thing isn't" : `${waiting} other things aren't`} for rent yet.{" "}
          <Link
            href="/new-products"
            className="font-semibold text-ink underline underline-offset-3"
          >
            Set prices for many at once
          </Link>
        </p>
      )}
      <ProductDialog open={adding === "product"} onClose={() => setAdding(null)} />
      <ProductDialog open={adding === "kit"} isKit onClose={() => setAdding(null)} />
      <ProductDialog
        key={editing?.id}
        open={editing !== null}
        product={editing}
        isKit={Boolean(editing?.contents.length)}
        onClose={() => setEditing(null)}
      />
      <ItemsDialog key={assigning?.slug} product={assigning} onClose={() => setAssigning(null)} />
      <ShopDialog
        shop={shop}
        open={shopDialog !== null}
        isOpening={shopDialog === "opening"}
        onClose={() => setShopDialog(null)}
      />
      <PapersDialog
        shop={shop}
        open={isChangingPapers}
        onClose={() => setIsChangingPapers(false)}
      />
    </>
  );
}

const countText = (count: number) => (count === 1 ? "1 item" : `${count} items`);

const hasNewPhoto = ({ photos }: Product) => photos.some(({ status }) => status === "WAITING");

function Thumbnail({ photo }: { photo: Product["photos"][0] | undefined }) {
  return photo?.status === "READY" ? (
    // biome-ignore lint/performance/noImgElement: a worker made it the right size.
    <img
      src={photo.small_url}
      alt=""
      loading="lazy"
      className="-my-1.5 size-10 rounded-sm bg-white object-contain ring-1 ring-rule"
    />
  ) : null;
}
