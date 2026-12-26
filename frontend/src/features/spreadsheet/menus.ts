/**
 * Inventario de menús de REQUIEM Spreadsheet (documento maestro, sección 4). Cada opción declara la fase en la que
 * funciona: las de una fase ya terminada (`phase <= CURRENT_PHASE`) están disponibles y DEBEN tener su comando (lo
 * verifica una prueba); el resto se muestra desactivado con «Próximamente», sin aparentar que funciona.
 */

/** Última fase terminada del plan de REQUIEM Spreadsheet. */
export const CURRENT_PHASE = 3;

export const MENU_IDS = ['file', 'home', 'insert', 'layout', 'formulas', 'data', 'review', 'view', 'automate', 'developer', 'ai', 'format', 'tools', 'extensions', 'help'] as const;
/** Menús que aparecen solo en contexto, como las pestañas contextuales de Excel: «Diseño de tabla» con la celda activa
 * dentro de una tabla, «Formato de forma» con un objeto de dibujo elegido, «Diseño de gráfico» con un gráfico,
 * «Analizar» y «Diseño» de tabla dinámica con la celda activa dentro de una tabla dinámica y «Segmentación» con una
 * segmentación de datos elegida. */
export const CONTEXT_MENU_IDS = ['tableDesign', 'shapeFormat', 'chartDesign', 'pivotAnalyze', 'pivotDesign', 'slicerTools'] as const;
export type ContextMenuId = (typeof CONTEXT_MENU_IDS)[number];
export type MenuId = (typeof MENU_IDS)[number] | ContextMenuId;
export type MenuItem = { id: string; phase: number; shortcut?: string } | { sep: true };

const sep = { sep: true } as const;
const at = (phase: number, ...ids: string[]): MenuItem[] => ids.map((id) => ({ id, phase }));

export const MENUS: Record<MenuId, MenuItem[]> = {
  file: [
    ...at(1, 'new', 'open', 'recent'), ...at(3, 'import'), sep,
    { id: 'save', phase: 1, shortcut: 'Ctrl+S' }, ...at(1, 'saveAs', 'saveCopy', 'rename'), ...at(3, 'export', 'download'), sep,
    ...at(11, 'share', 'publish'), ...at(3, 'print', 'printPreview'), sep,
    ...at(1, 'info', 'history'), ...at(11, 'versions', 'protect', 'inspect'), sep,
    ...at(1, 'settings', 'trash', 'account', 'helpLink', 'exit'),
  ],
  home: [
    { id: 'cut', phase: 1, shortcut: 'Ctrl+X' }, { id: 'copy', phase: 1, shortcut: 'Ctrl+C' }, { id: 'paste', phase: 1, shortcut: 'Ctrl+V' },
    ...at(1, 'pasteValues', 'pasteFormats', 'pasteTransposed', 'formatPainter'), sep,
    { id: 'bold', phase: 1, shortcut: 'Ctrl+B' }, { id: 'italic', phase: 1, shortcut: 'Ctrl+I' }, { id: 'underline', phase: 1, shortcut: 'Ctrl+U' },
    ...at(1, 'doubleUnderline', 'strike'), ...at(4, 'subscript', 'superscript'), sep,
    ...at(1, 'alignLeft', 'alignCenter', 'alignRight', 'alignTop', 'alignMiddle', 'alignBottom', 'wrap'), ...at(4, 'orientation', 'shrink'),
    ...at(1, 'indentMore', 'indentLess', 'merge', 'unmerge'), sep,
    ...at(1, 'decimalsMore', 'decimalsLess'), ...at(4, 'cellStyles', 'conditionalFormat', 'formatAsTable'), sep,
    ...at(4, 'insertCells'), ...at(1, 'insertRowAbove', 'insertRowBelow', 'insertColLeft', 'insertColRight'), ...at(4, 'deleteCells'),
    ...at(1, 'deleteRows', 'deleteCols', 'rowHeight', 'colWidth', 'hideRows', 'unhideRows', 'hideCols', 'unhideCols'), sep,
    { id: 'autosum', phase: 2, shortcut: 'Alt+=' }, { id: 'flashFill', phase: 5, shortcut: 'Ctrl+E' }, { id: 'find', phase: 4, shortcut: 'Ctrl+F' }, { id: 'replace', phase: 4, shortcut: 'Ctrl+H' },
    ...at(4, 'sortAsc', 'sortDesc', 'sort'), { id: 'filter', phase: 4, shortcut: 'Ctrl+Shift+L' },
    { id: 'fillDown', phase: 1, shortcut: 'Ctrl+D' }, { id: 'fillRight', phase: 1, shortcut: 'Ctrl+R' },
    { id: 'goTo', phase: 1, shortcut: 'Ctrl+G' }, ...at(4, 'goToSpecial', 'selectFormulas', 'selectConstants', 'selectCondFormats', 'selectValidation', 'selectObjects'), sep,
    ...at(1, 'clearAll', 'clearContents', 'clearFormats'),
  ],
  insert: [
    ...at(1, 'insertSheet', 'insertRowAbove', 'insertColLeft'), sep,
    ...at(4, 'table', 'pivotTable', 'chart', 'pivotChart', 'slicers'), sep,
    ...at(4, 'image', 'imageInCell', 'imageOverCells', 'shapes', 'icons', 'drawing', 'diagram', 'textBox'), sep,
    { id: 'link', phase: 4, shortcut: 'Ctrl+K' }, ...at(11, 'comment', 'note'), ...at(4, 'checkbox', 'dropdown'), sep,
    ...at(2, 'function'), ...at(10, 'namedFunction', 'form'), ...at(4, 'symbol', 'equation'), ...at(3, 'header', 'footer'),
    ...at(8, 'smartChips'), ...at(10, 'interactive'),
  ],
  layout: [
    ...at(4, 'themes', 'colors', 'fonts', 'effects'), sep,
    ...at(3, 'margins', 'pageOrientation', 'paperSize', 'printArea', 'pageBreaks', 'scale', 'fitToPage'), ...at(4, 'background'), sep,
    ...at(1, 'gridlines', 'headings'), sep,
    ...at(4, 'alignObjects', 'groupObjects', 'ungroupObjects', 'selectionPane'),
  ],
  formulas: [
    { id: 'insertFunction', phase: 2, shortcut: 'Shift+F3' }, ...at(2, 'functionLibrary', 'recentFunctions'), sep,
    ...at(2, 'fnFinancial', 'fnLogical', 'fnText', 'fnDate', 'fnLookup', 'fnMath', 'fnStats', 'fnEngineering', 'fnInfo', 'fnDatabase'), sep,
    ...at(3, 'nameManager', 'defineName'), ...at(2, 'refAbsolute', 'refRelative', 'refMixed'), sep,
    ...at(2, 'tracePrecedents', 'traceDependents'), ...at(4, 'evaluate'), ...at(2, 'errorCheck'), { id: 'showFormulas', phase: 2, shortcut: 'Ctrl+`' }, ...at(4, 'watchWindow'), sep,
    { id: 'calcNow', phase: 2, shortcut: 'F9' }, ...at(2, 'calcSheet', 'calcAuto', 'calcManual'),
  ],
  data: [
    ...at(3, 'getData', 'importData'), ...at(5, 'transform', 'refresh'), sep,
    ...at(4, 'sortAsc', 'sortDesc', 'sort'), { id: 'filter', phase: 4, shortcut: 'Ctrl+Shift+L' },
    // Las vistas de filtro son personales mientras otras personas trabajan en la hoja: llegan con la colaboración.
    ...at(4, 'clearFilter', 'reapplyFilter', 'advancedFilter'), ...at(11, 'filterViews'), ...at(4, 'slicers', 'validation', 'circleInvalid', 'clearCircles', 'dropdown'), sep,
    { id: 'flashFill', phase: 5, shortcut: 'Ctrl+E' }, ...at(5, 'removeDuplicates', 'trimSpaces', 'splitText', 'textToColumns', 'consolidate'), sep,
    // Esquema y subtotales, como Datos → Esquema de Excel.
    { id: 'group', phase: 4, shortcut: 'Alt+Shift+→' }, { id: 'ungroup', phase: 4, shortcut: 'Alt+Shift+←' },
    ...at(4, 'showDetail', 'hideDetail', 'clearOutline', 'outlineSettings', 'subtotals'), sep,
    ...at(8, 'relations', 'connections', 'queries', 'dataModel'), sep,
    ...at(9, 'whatIf', 'goalSeek', 'scenarios', 'dataTables', 'forecast'), ...at(5, 'columnStats', 'autoClean'),
  ],
  review: [
    ...at(6, 'spelling', 'dictionary', 'synonyms'), ...at(4, 'accessibility'), sep,
    ...at(11, 'comment', 'replies', 'mentions', 'note', 'resolveComments'), sep,
    ...at(11, 'protectSheet', 'protectBook', 'permissions'), ...at(1, 'history'), ...at(11, 'inspect'),
  ],
  view: [
    ...at(3, 'normalView', 'printView', 'pageBreakPreview'), ...at(4, 'customViews'), sep,
    ...at(1, 'zoomIn', 'zoomOut', 'zoom100', 'zoomSelection', 'fullscreen'), sep,
    ...at(1, 'formulaBar', 'gridlines', 'headings'), { id: 'outlineSymbols', phase: 4, shortcut: 'Ctrl+8' }, ...at(2, 'showFormulas'), ...at(11, 'showNotes', 'showComments'), sep,
    ...at(1, 'freezePanes', 'freezeTopRow', 'freezeFirstCol', 'unfreeze'), ...at(4, 'split'), sep,
    ...at(1, 'newWindow'), ...at(11, 'arrangeWindows'),
  ],
  automate: [
    ...at(10, 'createMacro', 'recordMacro', 'runMacro', 'editMacro', 'deleteMacro', 'assignMacro'), sep,
    ...at(10, 'createScript', 'runScript', 'manageScripts'), sep,
    ...at(10, 'createAutomation', 'scheduleAutomation', 'triggers', 'conditions', 'actions'),
  ],
  developer: [
    ...at(10, 'scriptEditor', 'codeEditor', 'macroManager'), sep,
    ...at(10, 'formControls', 'buttons', 'checkboxControl', 'optionButtons', 'comboBoxes', 'listBoxes', 'scrollBars', 'spinners', 'labels', 'textBoxes'), sep,
    ...at(10, 'properties', 'events', 'debug', 'logs'), ...at(3, 'xmlImport', 'xmlExport'), ...at(10, 'addins'),
  ],
  // Menú IA (documento maestro, 21.2 y 21.3): consultar, analizar, modificar con autorización y generar.
  ai: [
    ...at(6, 'aiAssistant', 'aiFormula', 'aiAnalyze', 'aiClean', 'aiReport'), sep,
    ...at(6, 'aiExplain', 'aiHistory'),
  ],
  format: [
    ...at(4, 'themes'), ...at(1, 'numberFormat', 'bold', 'italic', 'underline', 'strike', 'alignLeft', 'alignCenter', 'alignRight', 'wrap'),
    ...at(4, 'orientation'), ...at(1, 'merge', 'unmerge'), ...at(4, 'conditionalFormat', 'alternatingColors'), ...at(1, 'clearFormats'),
  ],
  tools: [...at(6, 'spelling'), ...at(11, 'notifications', 'protectSheet'), ...at(4, 'accessibility'), ...at(1, 'settings')],
  extensions: [...at(10, 'addins', 'runMacro', 'manageScripts')],
  help: [...at(1, 'helpLink', 'shortcuts'), ...at(2, 'functionList'), ...at(1, 'reportProblem')],
  // Diseño de tabla (contextual): propiedades, herramientas, opciones de estilo (casillas, con el botón de filtro) y
  // estilos, como en Excel (con la segmentación de datos de sus columnas).
  tableDesign: [
    ...at(4, 'renameTable', 'resizeTable'), sep,
    ...at(4, 'summarizePivot'), ...at(5, 'removeDuplicates'), ...at(4, 'convertToRange', 'slicers'), sep,
    ...at(4, 'tableHeaderRow', 'tableTotalRow', 'tableBandedRows', 'tableFirstCol', 'tableLastCol', 'tableBandedCols', 'tableFilterButton'), sep,
    ...at(4, 'tableStyles'),
  ],
  // Formato de forma (contextual): con una imagen, forma, cuadro de texto o ícono elegido, como en Excel.
  shapeFormat: [
    ...at(4, 'objectFormat', 'editText', 'altText'), sep,
    ...at(4, 'bringToFront', 'bringForward', 'sendBackward', 'sendToBack'), sep,
    ...at(4, 'alignObjects', 'groupObjects', 'ungroupObjects', 'selectionPane'), sep,
    ...at(4, 'rotateRight', 'rotateLeft', 'flipVertical', 'flipHorizontal'), sep,
    ...at(4, 'duplicateObjects', 'deleteObjects'),
  ],
  // Diseño de gráfico (contextual): con un gráfico elegido, como en Excel.
  chartDesign: [
    ...at(4, 'changeChartType', 'selectData', 'switchRowCol'), sep,
    ...at(4, 'chartElements', 'chartColors'), sep,
    ...at(4, 'saveChartImage'),
  ],
  // Analizar tabla dinámica (contextual): nombre y opciones, el campo activo, datos (actualizar y origen), acciones y
  // mostrar (con el gráfico dinámico y la segmentación de datos).
  pivotAnalyze: [
    ...at(4, 'pivotRename', 'pivotOptions'), sep,
    ...at(4, 'pivotFieldSettings', 'pivotExpandField', 'pivotCollapseField'), sep,
    ...at(4, 'pivotRefresh', 'pivotRefreshAll', 'pivotChangeSource'), sep,
    ...at(4, 'pivotClear', 'pivotMove', 'pivotDelete'), sep,
    ...at(4, 'pivotFieldList', 'pivotHeaders', 'pivotChart', 'slicers'),
  ],
  // Diseño de tabla dinámica (contextual): subtotales, totales generales, diseño de informe y estilos, como en Excel.
  pivotDesign: [
    ...at(4, 'pivotSubtotalsOff', 'pivotSubtotalsBottom', 'pivotSubtotalsTop'), sep,
    ...at(4, 'pivotGrandOff', 'pivotGrandOn', 'pivotGrandRows', 'pivotGrandCols'), sep,
    ...at(4, 'pivotCompact', 'pivotOutline', 'pivotTabular'), sep,
    ...at(4, 'pivotStyleLight', 'pivotStyleMedium', 'pivotStyleNone'),
  ],
  // Segmentación (contextual): con una segmentación de datos elegida; su configuración, sus elementos (la lista con
  // casillas, para el teclado), borrar su filtro y, como cualquier objeto, formato (tamaño y posición), texto
  // alternativo, organizar, duplicar y eliminar.
  slicerTools: [
    ...at(4, 'slicerSettings', 'slicerItems', 'slicerClear'), sep,
    ...at(4, 'objectFormat', 'altText'), sep,
    ...at(4, 'bringToFront', 'bringForward', 'sendBackward', 'sendToBack'), sep,
    ...at(4, 'alignObjects', 'groupObjects', 'ungroupObjects', 'selectionPane'), sep,
    ...at(4, 'duplicateObjects', 'deleteObjects'),
  ],
};

/** Opciones de la fase en curso que ya están terminadas y probadas (se habilitan sin esperar a cerrar la fase). */
export const READY_EARLY: ReadonlySet<string> = new Set<string>([
  'find', 'replace', 'sortAsc', 'sortDesc', 'sort', 'filter', 'clearFilter', 'reapplyFilter', 'advancedFilter', 'validation', 'dropdown', 'circleInvalid', 'clearCircles',
  'conditionalFormat', 'insertCells', 'deleteCells', 'subscript', 'superscript', 'orientation', 'shrink', 'table', 'formatAsTable', 'cellStyles', 'link',
  'renameTable', 'resizeTable', 'convertToRange', 'tableHeaderRow', 'tableTotalRow', 'tableBandedRows', 'tableFirstCol', 'tableLastCol',
  'tableBandedCols', 'tableFilterButton', 'tableStyles',
  'group', 'ungroup', 'showDetail', 'hideDetail', 'clearOutline', 'outlineSettings', 'subtotals', 'outlineSymbols',
  'evaluate', 'watchWindow', 'goToSpecial', 'selectFormulas', 'selectConstants', 'selectCondFormats', 'selectValidation',
  'image', 'imageOverCells', 'shapes', 'icons', 'textBox', 'selectObjects', 'alignObjects', 'groupObjects', 'ungroupObjects', 'selectionPane',
  'objectFormat', 'editText', 'altText', 'bringToFront', 'bringForward', 'sendBackward', 'sendToBack', 'rotateRight', 'rotateLeft', 'flipVertical',
  'flipHorizontal', 'duplicateObjects', 'deleteObjects',
  'chart', 'changeChartType', 'selectData', 'switchRowCol', 'chartElements', 'chartColors', 'saveChartImage',
  'pivotTable', 'summarizePivot', 'pivotRename', 'pivotOptions', 'pivotFieldSettings', 'pivotExpandField', 'pivotCollapseField', 'pivotRefresh',
  'pivotRefreshAll', 'pivotChangeSource', 'pivotClear', 'pivotMove', 'pivotDelete', 'pivotFieldList', 'pivotHeaders', 'pivotSubtotalsOff',
  'pivotSubtotalsBottom', 'pivotSubtotalsTop', 'pivotGrandOff', 'pivotGrandOn', 'pivotGrandRows', 'pivotGrandCols', 'pivotCompact', 'pivotOutline',
  'pivotTabular', 'pivotStyleLight', 'pivotStyleMedium', 'pivotStyleNone', 'pivotChart',
  'slicers', 'slicerSettings', 'slicerItems', 'slicerClear',
  'split',
  'customViews',
  'symbol', 'alternatingColors', 'accessibility', 'spelling',
  'checkbox',
  'imageInCell',
  'removeDuplicates', 'textToColumns', 'splitText', 'trimSpaces', 'autoClean', 'columnStats', 'consolidate', 'flashFill',
  'aiAssistant', 'aiFormula', 'aiAnalyze', 'aiClean', 'aiReport', 'aiExplain', 'aiHistory',
]);

export const isAvailable = (item: { id: string; phase: number }) => item.phase <= CURRENT_PHASE || READY_EARLY.has(item.id);

/** Ids de los comandos disponibles hoy (en cualquier menú): todos deben estar implementados. */
export const AVAILABLE_COMMANDS: string[] = [
  ...new Set(Object.values(MENUS).flat().filter((i): i is { id: string; phase: number } => 'id' in i && isAvailable(i)).map((i) => i.id)),
];
