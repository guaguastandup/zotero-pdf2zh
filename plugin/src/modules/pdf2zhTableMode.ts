export type TableMode = "preserve" | "fixed" | "adaptive";

/** Translating table text uses cell-stable layout. Leaving it off keeps
the source glyphs.

An empty mode is not "leave the table alone": the body translator can still
rewrite table text and slide a label into the next cell. `preserve` puts
those glyphs back. The second preference used to select BabelDOC's
experimental reflow and is ignored.
*/
export function tableModeFromPref(
    value: unknown,
    translateTableText: unknown,
): TableMode | "" {
    void value;
    return translateTableText === true ? "fixed" : "preserve";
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
