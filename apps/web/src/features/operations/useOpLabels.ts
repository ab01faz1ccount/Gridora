import { useMemo } from "react";
import { useOperationCatalog, useOperationDescriptors } from "@/api/operations";
import { usePrefs } from "@/state/prefs";
import { opEntries } from "./searchOps";

/** Operation type -> its plain-language label, for the operations that work on a sheet range (empty until the catalog loads). */
export function useOpLabels(): ReadonlyMap<string, string> {
  const locale = usePrefs((s) => s.locale);
  const descriptors = useOperationDescriptors();
  const catalog = useOperationCatalog(locale);
  return useMemo(() => {
    if (!descriptors.data || !catalog.data) return new Map<string, string>();
    return new Map(opEntries(descriptors.data.filter((d) => d.targets.includes("sheet_range")), catalog.data).map((e) => [e.type, e.label]));
  }, [descriptors.data, catalog.data]);
}
