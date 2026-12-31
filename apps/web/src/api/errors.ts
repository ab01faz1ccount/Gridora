import { ERROR_CODES } from "@contracts";
import type { MessageKey } from "@/i18n";
import { ApiError } from "./client";

const KNOWN = new Set<string>([...ERROR_CODES, "network"]);

/**
 * Engine/operation reasons (ErrorDetail.code) that have their own plain-language message
 * (docs/UX_SPEC.md F1, F4). The more specific message wins over the generic code message.
 */
const REASONS: Record<string, MessageKey> = {
  "xlsx.legacy_xls": "error.reason.legacy_xls",
  "xlsx.encrypted": "error.reason.encrypted",
  "xlsx.encrypted_or_legacy": "error.reason.encrypted_or_legacy",
  "xlsx.strict_ooxml": "error.reason.strict_ooxml",
  "xlsx.macro_enabled_extension": "error.reason.macro_extension",
  too_large_for_history: "error.reason.too_large_for_history",
  "history.full": "error.reason.history_full",
  "history.nothing_to_undo": "error.reason.nothing_to_undo",
  "history.nothing_to_redo": "error.reason.nothing_to_redo",
  "price.not_found": "error.reason.price_not_found",
  "price.unit_unknown": "error.reason.price_unit_unknown",
  "price.bad_url": "error.reason.price_bad_url",
  "price.blocked_host": "error.reason.price_blocked_host",
  "price.dns_failed": "error.reason.price_dns_failed",
  "price.timeout": "error.reason.price_timeout",
  "price.disabled": "error.reason.price_disabled",
  "pivot.output_not_empty": "error.reason.pivot_output_not_empty",
  "price.page_error": "error.reason.price_page_error",
  "price.unreachable": "error.reason.price_unreachable",
  "price.too_many_redirects": "error.reason.price_unreachable",
  "validation.bad_items": "error.reason.validation_bad_items",
  "validation.list_too_long": "error.reason.validation_list_too_long",
  "validation.bad_source": "error.reason.validation_bad_source",
  "validation.only_lists": "error.reason.validation_only_lists",
  "validation.overlaps_locked": "error.reason.validation_overlaps_locked",
  "validation.no_change": "error.reason.validation_no_change",
  "format.bad_border": "error.reason.format_bad_border",
  "rowheight.out_of_range": "error.reason.rowheight_out_of_range",
  "rowheight.bad_rows": "error.reason.rowheight_bad_rows",
  "rowheight.no_change": "error.reason.rowheight_no_change",
  "rowheight.after_structure": "error.reason.rowheight_after_structure",
  "merge.overlaps": "error.reason.merge_overlaps",
  "merge.single_cell": "error.reason.merge_single_cell",
  "merge.out_of_range": "error.reason.merge_out_of_range",
  "merge.too_large": "error.reason.merge_too_large",
  "condformat.bad_color": "error.reason.condformat_bad_color",
  "condformat.bad_operator": "error.reason.condformat_bad_operator",
  "condformat.needs_value": "error.reason.condformat_needs_value",
  "condformat.needs_look": "error.reason.condformat_needs_look",
  "condformat.only_simple": "error.reason.condformat_only_simple",
  "condformat.text_too_long": "error.reason.condformat_text_too_long",
  "condformat.too_many": "error.reason.condformat_too_many",
  "condformat.no_change": "error.reason.condformat_no_change",
  "pivot.no_values": "error.reason.pivot_no_values",
  "pivot.output_in_source": "error.reason.pivot_output_in_source",
  "pivot.result_too_large": "error.reason.pivot_result_too_large",
  "pivot.bad_source": "error.reason.pivot_bad_source",
  "pivot.too_large": "error.reason.pivot_too_large",
  "pivot.output_has_formula": "error.reason.pivot_output_has_formula",
  "goal_seek.same_cell": "error.reason.goal_same_cell",
  "goal_seek.target_not_formula": "error.reason.goal_target_not_formula",
  "goal_seek.changing_is_formula": "error.reason.goal_changing_is_formula",
  "goal_seek.changing_not_number": "error.reason.goal_changing_not_number",
  "goal_seek.target_not_number": "error.reason.goal_target_not_number",
  "version.same": "error.reason.version_same",
  "version.newer": "error.reason.version_newer",
  "version.unreachable": "error.reason.version_unreachable",
  "version.not_restorable": "error.reason.version_not_restorable",
  "version.too_many": "error.reason.version_too_many",
  "edit.formulas_unsupported": "error.reason.formulas_unsupported",
  "edit.protected_formula_cell": "error.reason.protected_formula_cell",
  "edit.out_of_range": "error.reason.out_of_range",
  "edit.formula_syntax": "error.reason.edit_formula_syntax",
  "sheet.bad_name": "error.reason.sheet_bad_name",
  "sheet.name_taken": "error.reason.sheet_name_taken",
  "sheet.same_name": "error.reason.sheet_same",
  "sheet.same_state": "error.reason.sheet_same",
  "sheet.last_visible": "error.reason.sheet_last_visible",
  "sheet.last_sheet": "error.reason.sheet_last_sheet",
  "sheet.defined_name": "error.reason.sheet_refers",
  "sheet.charts_or_links": "error.reason.sheet_refers",
  "sheet.rule_refers": "error.reason.sheet_refers",
  "sheet.bound_names": "error.reason.sheet_bound",
  "sheet.chartsheets": "error.reason.sheet_chartsheets",
  "sheet.has_parts": "error.reason.sheet_parts",
  "sheet.array_formulas": "error.reason.sheet_array",
  "sheet.too_many": "error.reason.sheet_limit",
  "sheet.out_of_range": "error.reason.out_of_range",
  "structure.out_of_range": "error.reason.out_of_range",
  "structure.unsupported_feature": "error.reason.structure_unsupported",
  "structure.array_formulas": "error.reason.structure_array",
  "structure.spill": "error.reason.structure_spill",
  "structure.content_overflow": "error.reason.structure_overflow",
  "filter.sheet_has_table": "error.reason.filterHasTable",
  "filter.locked": "error.reason.filterLocked",
  "range_has_formulas": "error.reason.rangeHasFormulas",
  "would_overwrite": "error.reason.wouldOverwrite",
  "mixed_column_types": "error.reason.mixedTypes",
  "range_has_error_values": "error.reason.errorValues",
  "unsupported_target": "error.reason.unsupportedTarget",
  "unknown_column": "error.reason.unknownColumn",
  "result_too_large": "error.reason.resultTooLarge",
  "table_not_found": "error.reason.tableNotFound",
  "chart_too_many_categories": "error.reason.chartTooMany",
  "engine.not_implemented": "error.reason.not_implemented",
  "edit.string_too_long": "error.reason.string_too_long",
  "stub.xlsx_unsupported": "error.reason.stub_xlsx",
  "stub.formulas_unsupported": "error.reason.formulas_unsupported",
  "operation.confirm_required": "error.reason.confirm_required",
  "auth.username_invalid": "error.reason.username_invalid",
  "auth.username_taken": "error.reason.username_taken",
  "auth.password_too_short": "error.reason.password_too_short",
  "auth.password_common": "error.reason.password_common",
  "auth.password_too_long": "error.reason.password_too_long",
  "auth.password_unchanged": "error.reason.password_unchanged",
  "auth.registration_disabled": "error.reason.registration_disabled",
  "auth.registration_full": "error.reason.registration_full",
  "quota.workspaces": "error.reason.quota_workspaces",
  "quota.storage": "error.reason.quota_storage",
};

export function reasonOf(e: unknown): string | undefined {
  if (!(e instanceof ApiError)) return undefined;
  return e.details.map((d) => d.code).find((c) => c in REASONS);
}

/** Catalog key for an error. Unknown codes fall back to a generic message, never to raw text. */
/** The plain-language message for one reason code (a refresh of several prices reports one per link). */
export const reasonKey = (code: string): MessageKey => REASONS[code] ?? "error.generic";

export function errorKey(e: unknown): MessageKey {
  const reason = reasonOf(e);
  if (reason) return REASONS[reason] as MessageKey;
  if (e instanceof ApiError && KNOWN.has(e.code)) return `error.${e.code}` as MessageKey;
  return "error.generic";
}

/** True when the message should offer "Convert to Data Table" (docs/UX_SPEC.md F4). */
export function isTooLargeForHistory(e: unknown): boolean {
  return reasonOf(e) === "too_large_for_history";
}
