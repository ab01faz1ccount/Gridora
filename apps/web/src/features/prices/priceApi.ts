// Prices read from a product link (docs: a cell holds the rial price; the link is kept beside it).
import type { CellsChangedResult } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/api/client";

export type PriceUnit = "rial" | "toman";

export interface PriceLink {
  r: number;
  c: number;
  url: string;
  unit: PriceUnit | null;
  price: number | null;
  checked_at: string | null;
}

export interface RefreshItem { r: number; c: number; ok: boolean; price: number | null; error: string | null }
export interface AddResult { link: PriceLink; result: CellsChangedResult }
export interface RefreshResult { items: RefreshItem[]; result: CellsChangedResult | null }

/** A text that is only a web address. */
export const isUrl = (text: string): boolean => /^https?:\/\/[^\s/$.?#][^\s]*$/i.test(text.trim());

export const linksPath = (wb: string, sheet: string): string => `/workbooks/${wb}/sheets/${sheet}/price-links`;

export function usePriceLinks(wb: string, sheet: string, version: number): Map<string, PriceLink> {
  const q = useQuery({
    queryKey: ["price-links", wb, sheet, version], staleTime: 0, retry: false,
    queryFn: () => api.get<{ links: PriceLink[] }>(linksPath(wb, sheet)),
  });
  return new Map((q.data?.links ?? []).map((l) => [`${l.r}:${l.c}`, l]));
}

export const removePriceLink = (wb: string, sheet: string, r: number, c: number) =>
  api.delete<{ links: PriceLink[] }>(`${linksPath(wb, sheet)}?r=${r}&c=${c}`);

/** The raw price shown on the page when the page does not say toman or rial (the person has to say). */
export function unknownUnitAmount(e: unknown): string | null {
  if (!(e instanceof ApiError)) return null;
  const d = e.details?.find((x) => x.code === "price.unit_unknown");
  return d ? (d.message ?? "") : null;
}
