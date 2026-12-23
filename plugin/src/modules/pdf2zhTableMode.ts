export type TableMode = "preserve" | "fixed" | "adaptive";

/** Cell-stable layout is the prettier-tables option. Leaving translation off
keeps the source glyphs.

An empty mode is not "leave the table alone": the body translator can still
rewrite table text and slide a label into the next cell. `preserve` puts
those glyphs back. Translating without the prettier option keeps the engine's
own table path.
*/
export function tableModeFromPref(
    value: unknown,
    translateTableText: unknown,
): TableMode | "" {
    if (translateTableText !== true) return "preserve";
    return value === true ? "fixed" : "";
}

/** Missing capabilities mean an old Server; malformed responses remain errors. */
export function supportsTableMode(mode: TableMode, payload: unknown): boolean {
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
        throw new Error("Invalid Server capability response.");
    }
    if (!("tableModes" in payload)) return false;
    const modes = payload.tableModes;
    if (
        !Array.isArray(modes) ||
        modes.some((value) => typeof value !== "string")
    ) {
        throw new Error("Invalid Server tableModes capability.");
    }
    return modes.includes(mode);
}
