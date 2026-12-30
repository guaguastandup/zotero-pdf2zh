export enum PDFType {
    MONO = "mono",
    BILINGUAL = "bilingual",
    DUAL = "dual",
    MONO_CUT = "mono-cut",
    DUAL_CUT = "dual-cut",
    CROP_COMPARE = "crop-compare",
    COMPARE = "compare",
    ORIGIN_CUT = "origin-cut",
    ORIGIN = "origin",
    UNKNOWN = "unknown",
}

export interface WenyiOptions {
    prompt_genre?: "academic" | "literary";
    pipeline?: {
        book_understanding?: boolean;
        translation_mode?: "standard" | "three_draft_synthesis";
        polish?: boolean;
        review?: boolean;
        annotation_alignment?: boolean;
    };
    output?: {
        bilingual_order?: "target_first" | "source_first";
    };
    model?: {
        thinking?: boolean;
        reasoning_effort?: "low" | "high" | "max";
    };
}

export interface ServerConfig {
    omniArxiv?: string;
    omniBilingual?: boolean;
    omniFont?: "sans" | "serif" | "kai";
    omniRetry?: {
        pref: string;
        job: string;
        revision: number;
        compileOnly: boolean;
    };
    omniService?: string;
    glossaryCsv?: string;
    serverUrl: string;
    threadNum: string;
    qps: string;
    poolSize: string;
    engine: string;
    service: string;
    next_service: string;

    skipLastPages: string;
    sourceLang: string;
    targetLang: string;
    // generate
    mono: string;
    mono_cut: string;
    dual: string;
    dual_cut: string;
    crop_compare: string;
    compare: string;

    // pdf1x专用配置
    babeldoc: string;
    skipSubsetFonts: string;
    fontFile: string;

    // pdf2x专用配置
    ocr: string;
    autoOcr: string;
    transFirst: string;
    noWatermark: string;
    fontFamily: string;
    dualMode: string;
    saveGlossary: string;
    disableGlossary: string;
    noDual: string;
    noMono: string;
    skipClean: string;
    disableRichTextTranslate: string;
    enhanceCompatibility: string;
    mathCompatibility?: string;
    translateTableText: string;
    skipReferences: string;
    tableMode?: import("./pdf2zhTableMode").TableMode | "";
    ignoreCache: string;
    onlyIncludeTranslatedPage: string;
    wenyi?: WenyiOptions;
}

export interface PDFOperationOptions {
    rename: boolean;
    openAfterProcess: boolean;
}

export type JobProgressPhase =
    | "submitting"
    | "accepted"
    | "running"
    | "importing"
    | "file-done"
    | "file-cancelled"
    | "file-failed";

export interface JobProgressUpdate {
    engine?: string;
    omniAction?: {
        label: string;
        run: (notice: (value: string) => void) => Promise<void | string>;
        fallback?: () => Promise<void>;
    };
    omniJob?: string;
    omniControls?: import("./omniPaper").OmniControls;
    phase: JobProgressPhase;
    fileName: string;
    endpoint: string;
    current: number;
    total: number;
    taskId?: string;
    effects?: Partial<
        Record<
            "references" | "math" | "tables",
            {
                status: string;
                count?: number;
                preserved?: number;
                fonts?: number;
                rules?: number;
            }
        >
    >;
    percent?: number;
    detail?: string;
    error?: string;
}
