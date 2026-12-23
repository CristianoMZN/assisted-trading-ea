#ifndef ASSISTED_TRADING_PANEL_MQH
#define ASSISTED_TRADING_PANEL_MQH

#include "Types.mqh"
#include "Json.mqh"
#include "ExecutionLevelMath.mqh"

string PANEL_PREFIX = "ATEA_";

#define PANEL_TAB_INICIO 0
#define PANEL_TAB_CONFIG 1
#define PANEL_TAB_AJUDA  2
#define PANEL_TAB_COUNT  3

#define PANEL_ITEM_RECT   1
#define PANEL_ITEM_LABEL  2
#define PANEL_ITEM_EDIT   3
#define PANEL_ITEM_BUTTON 4

#define PANEL_X 8
#define PANEL_Y 15
#define PANEL_W 520
#define PANEL_CONTENT_TOP 84
#define PANEL_BOTTOM_MARGIN 14
#define PANEL_TOP_OFFSET 4

struct PanelGroup
  {
   int tab;
   int natural_cy;
   int natural_h;
   int current_cy;
  };

struct PanelLayoutItem
  {
   string name;
   int tab;
   int kind;
   int group_index;
   int offset_y;
   int x;
   int w;
   int h;
   int applied_y;
   bool visible;
  };

PanelGroup g_panel_groups[];
PanelLayoutItem g_panel_items[];
int g_current_group = -1;
int g_panel_tab = PANEL_TAB_INICIO;
int g_help_cursor = 8;
int g_help_line_index = 0;

// Host chart appearance saved only when InpDedicatedBoletaWindow is enabled.
bool g_host_props_saved = false;
bool g_saved_chart_show = true;
color g_saved_chart_bg_color = clrBlack;
bool g_saved_chart_foreground = false;

// In-session separation state (DESACOPLAR/ACOPLAR inside MT5).
bool g_separation_active = false;
long g_separated_candles_chart_id = 0;
string g_panel_action_message = "";

string PanelFullName(const string short_name)
  {
   return PANEL_PREFIX + short_name;
  }

void PanelDeleteAllObjects()
  {
   for(int i = ObjectsTotal(0) - 1; i >= 0; i--)
     {
      string name = ObjectName(0, i);
      if(StringFind(name, PANEL_PREFIX) == 0)
         ObjectDelete(0, name);
     }
  }

void PanelSetText(const string short_name, const string value)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      return;
   if(ObjectGetString(0, name, OBJPROP_TEXT) != value)
      ObjectSetString(0, name, OBJPROP_TEXT, value);
  }

void PanelSetColorProp(const string short_name, const ENUM_OBJECT_PROPERTY_INTEGER prop, const color value)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      return;
   if((color)ObjectGetInteger(0, name, prop) != value)
      ObjectSetInteger(0, name, prop, value);
  }

void PanelSetSelectable(const string short_name, const bool selectable)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      return;
   if((bool)ObjectGetInteger(0, name, OBJPROP_SELECTABLE) != selectable)
      ObjectSetInteger(0, name, OBJPROP_SELECTABLE, selectable);
  }

void PanelResetButtonState(const string short_name)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      return;
   if((bool)ObjectGetInteger(0, name, OBJPROP_STATE))
      ObjectSetInteger(0, name, OBJPROP_STATE, false);
  }

void PanelEnsureRect(const string short_name, const int x, const int y, const int w, const int h,
                     const color fill, const color border)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      ObjectCreate(0, name, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, name, OBJPROP_XSIZE, w);
   ObjectSetInteger(0, name, OBJPROP_YSIZE, h);
   ObjectSetInteger(0, name, OBJPROP_BGCOLOR, fill);
   ObjectSetInteger(0, name, OBJPROP_COLOR, border);
   ObjectSetInteger(0, name, OBJPROP_BACK, false);
   ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
   ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
  }

void PanelEnsureLabel(const string short_name, const int x, const int y, const string text,
                      const color text_color, const int font_size)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      ObjectCreate(0, name, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, name, OBJPROP_COLOR, text_color);
   ObjectSetInteger(0, name, OBJPROP_FONTSIZE, font_size);
   ObjectSetString(0, name, OBJPROP_FONT, "Tahoma");
   ObjectSetString(0, name, OBJPROP_TEXT, text);
   ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
   ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
  }

void PanelEnsureEdit(const string short_name, const int x, const int y, const int w, const string value)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      ObjectCreate(0, name, OBJ_EDIT, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, name, OBJPROP_XSIZE, w);
   ObjectSetInteger(0, name, OBJPROP_YSIZE, 24);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clrBlack);
   ObjectSetInteger(0, name, OBJPROP_BGCOLOR, clrWhite);
   ObjectSetInteger(0, name, OBJPROP_FONTSIZE, 9);
   ObjectSetString(0, name, OBJPROP_FONT, "Tahoma");
   ObjectSetString(0, name, OBJPROP_TEXT, value);
   ObjectSetInteger(0, name, OBJPROP_SELECTABLE, true);
   ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
   ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
  }

void PanelEnsureButton(const string short_name, const int x, const int y, const int w, const int h,
                       const string text, const color bg, const int font_size)
  {
   string name = PanelFullName(short_name);
   if(ObjectFind(0, name) < 0)
      ObjectCreate(0, name, OBJ_BUTTON, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, name, OBJPROP_XSIZE, w);
   ObjectSetInteger(0, name, OBJPROP_YSIZE, h);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clrWhite);
   ObjectSetInteger(0, name, OBJPROP_BGCOLOR, bg);
   ObjectSetInteger(0, name, OBJPROP_FONTSIZE, font_size);
   ObjectSetString(0, name, OBJPROP_FONT, "Tahoma");
   ObjectSetString(0, name, OBJPROP_TEXT, text);
   ObjectSetInteger(0, name, OBJPROP_BACK, false);
   ObjectSetInteger(0, name, OBJPROP_SELECTABLE, true);
   ObjectSetInteger(0, name, OBJPROP_STATE, false);
   ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
   ObjectSetInteger(0, name, OBJPROP_ZORDER, 20);
   ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
  }

void PanelRegisterItem(const int tab, const string short_name, const int kind, const int x,
                       const int cy, const int w, const int h)
  {
   if(g_current_group < 0 || g_current_group >= ArraySize(g_panel_groups))
      return;
   int count = ArraySize(g_panel_items);
   ArrayResize(g_panel_items, count + 1);
   g_panel_items[count].name = short_name;
   g_panel_items[count].tab = tab;
   g_panel_items[count].kind = kind;
   g_panel_items[count].group_index = g_current_group;
   g_panel_items[count].offset_y = cy - g_panel_groups[g_current_group].natural_cy;
   g_panel_items[count].x = x;
   g_panel_items[count].w = w;
   g_panel_items[count].h = h;
   // PanelEnsure* already placed the object at PANEL_CONTENT_TOP + cy.
   g_panel_items[count].applied_y = PANEL_CONTENT_TOP + cy;
   g_panel_items[count].visible = true;
  }

void PanelAddCard(const int tab, const string short_name, const int cy, const int h)
  {
   int gcount = ArraySize(g_panel_groups);
   ArrayResize(g_panel_groups, gcount + 1);
   g_panel_groups[gcount].tab = tab;
   g_panel_groups[gcount].natural_cy = cy;
   g_panel_groups[gcount].natural_h = h;
   g_panel_groups[gcount].current_cy = cy;
   g_current_group = gcount;

   PanelEnsureRect(short_name, 16, PANEL_CONTENT_TOP + cy, 476, h, C'31,39,49', C'58,68,80');
   PanelRegisterItem(tab, short_name, PANEL_ITEM_RECT, 16, cy, 476, h);
  }

void PanelAddLabel(const int tab, const string short_name, const int x, const int cy, const string text,
                   const color text_color, const int font_size, const int line_h)
  {
   PanelEnsureLabel(short_name, x, PANEL_CONTENT_TOP + cy, text, text_color, font_size);
   PanelRegisterItem(tab, short_name, PANEL_ITEM_LABEL, x, cy, 0, line_h);
  }

void PanelAddEditField(const int tab, const string short_name, const int x, const int cy,
                       const int w, const string value)
  {
   PanelEnsureEdit(short_name, x, PANEL_CONTENT_TOP + cy, w, value);
   PanelRegisterItem(tab, short_name, PANEL_ITEM_EDIT, x, cy, w, 24);
  }

void PanelAddButtonField(const int tab, const string short_name, const int x, const int cy,
                         const int w, const int h, const string text, const color bg, const int font_size)
  {
   PanelEnsureButton(short_name, x, PANEL_CONTENT_TOP + cy, w, h, text, bg, font_size);
   PanelRegisterItem(tab, short_name, PANEL_ITEM_BUTTON, x, cy, w, h);
  }

void PanelAddHelpHeader(const string text)
  {
   string short_name = "AJUDA_H" + IntegerToString(g_help_line_index++);
   PanelAddLabel(PANEL_TAB_AJUDA, short_name, 26, g_help_cursor, text, clrLightSkyBlue, 9, 14);
   g_help_cursor += 20;
  }

void PanelAddHelpBody(const string text)
  {
   string short_name = "AJUDA_L" + IntegerToString(g_help_line_index++);
   PanelAddLabel(PANEL_TAB_AJUDA, short_name, 26, g_help_cursor, text, C'215,223,232', 9, 14);
   g_help_cursor += 14;
  }

void PanelSaveAndIsolateHostChart()
  {
   if(!g_host_props_saved)
     {
      g_saved_chart_show = (ChartGetInteger(0, CHART_SHOW) != 0);
      g_saved_chart_bg_color = (color)ChartGetInteger(0, CHART_COLOR_BACKGROUND);
      g_saved_chart_foreground = (ChartGetInteger(0, CHART_FOREGROUND) != 0);
      g_host_props_saved = true;
     }

   // Hide candles, scales, axes and indents; graphical objects remain drawn.
   ChartSetInteger(0, CHART_SHOW, false);
   ChartSetInteger(0, CHART_COLOR_BACKGROUND, C'24,30,38');
   ChartSetInteger(0, CHART_FOREGROUND, false);
  }

void PanelApplyDedicatedHostChart()
  {
   if(!InpDedicatedBoletaWindow)
      return;
   PanelSaveAndIsolateHostChart();
  }

void PanelRestoreHostChart()
  {
   if(!g_host_props_saved)
      return;
   ChartSetInteger(0, CHART_SHOW, g_saved_chart_show);
   ChartSetInteger(0, CHART_COLOR_BACKGROUND, g_saved_chart_bg_color);
   ChartSetInteger(0, CHART_FOREGROUND, g_saved_chart_foreground);
   g_host_props_saved = false;
  }

bool PanelApplyDockButtonVisual(const bool show_acoplar)
  {
   string name = PanelFullName("DOCK");
   if(ObjectFind(0, name) < 0)
      return false;
   bool changed = false;
   string text = (show_acoplar ? "ACOPLAR" : "DESACOPLAR");
   color bg = (show_acoplar ? C'35,91,130' : C'45,54,66');
   if(ObjectGetString(0, name, OBJPROP_TEXT) != text)
     {
      ObjectSetString(0, name, OBJPROP_TEXT, text);
      changed = true;
     }
   if((color)ObjectGetInteger(0, name, OBJPROP_BGCOLOR) != bg)
     {
      ObjectSetInteger(0, name, OBJPROP_BGCOLOR, bg);
      changed = true;
     }
   if(!(bool)ObjectGetInteger(0, name, OBJPROP_SELECTABLE))
     {
      ObjectSetInteger(0, name, OBJPROP_SELECTABLE, true);
      changed = true;
     }
   if((bool)ObjectGetInteger(0, name, OBJPROP_STATE))
     {
      ObjectSetInteger(0, name, OBJPROP_STATE, false);
      changed = true;
     }
   return changed;
  }

bool PanelSyncDockButton()
  {
   return PanelApplyDockButtonVisual(g_separation_active || ChartGetInteger(0, CHART_IS_DOCKED) == 0);
  }

void PanelComputeGroupPositions(const int available_h)
  {
   for(int tab = 0; tab < PANEL_TAB_COUNT; tab++)
     {
      int group_count = 0;
      int sum_h = 0;
      for(int g = 0; g < ArraySize(g_panel_groups); g++)
         if(g_panel_groups[g].tab == tab)
           {
            group_count++;
            sum_h += g_panel_groups[g].natural_h;
           }
      int gaps = (group_count > 1 ? group_count - 1 : 0);
      int gap_px = (gaps > 0 ? 2 : 0);
      int top_offset = PANEL_TOP_OFFSET;
      int natural_stack = PANEL_TOP_OFFSET + sum_h + gaps * 4;

      if(available_h >= natural_stack && group_count > 0)
        {
         int extra = available_h - natural_stack;
         int bonus = (gaps > 0 ? extra / gaps : 0);
         if(bonus > 28)
            bonus = 28;
         gap_px = (gaps > 0 ? 4 + bonus : 0);
         int remaining = extra - bonus * gaps;
         top_offset = PANEL_TOP_OFFSET + remaining / 2;
        }

      for(int g2 = 0; g2 < ArraySize(g_panel_groups); g2++)
         if(g_panel_groups[g2].tab == tab)
           {
            g_panel_groups[g2].current_cy = top_offset;
            top_offset += g_panel_groups[g2].natural_h + gap_px;
           }
     }
  }

void PanelApplyChrome(const bool force_redraw)
  {
   bool changed = false;
   int chart_height = (int)ChartGetInteger(0, CHART_HEIGHT_IN_PIXELS);
   if(chart_height <= 0)
      chart_height = 600;
   int visible_bottom = chart_height - 14;
   int bg_height = chart_height - PANEL_Y - 10;
   if(bg_height < 140)
      bg_height = 140;

   PanelComputeGroupPositions(chart_height - PANEL_CONTENT_TOP - PANEL_BOTTOM_MARGIN);

   string bg = PanelFullName("BG");
   if(ObjectFind(0, bg) >= 0 && (int)ObjectGetInteger(0, bg, OBJPROP_YSIZE) != bg_height)
     {
      ObjectSetInteger(0, bg, OBJPROP_YSIZE, bg_height);
      changed = true;
     }

   if(g_panel_tab < 0 || g_panel_tab >= PANEL_TAB_COUNT)
      g_panel_tab = PANEL_TAB_INICIO;

   string tab_names[PANEL_TAB_COUNT] = {"TAB_INICIO", "TAB_CONFIG", "TAB_AJUDA"};
   for(int tab = 0; tab < PANEL_TAB_COUNT; tab++)
     {
      string short_name = tab_names[tab];
      bool active = (g_panel_tab == tab);
      color bg_color = (active ? C'35,91,130' : C'45,54,66');
      string tab_obj = PanelFullName(short_name);
      if(ObjectFind(0, tab_obj) >= 0 && (color)ObjectGetInteger(0, tab_obj, OBJPROP_BGCOLOR) != bg_color)
        {
         ObjectSetInteger(0, tab_obj, OBJPROP_BGCOLOR, bg_color);
         changed = true;
        }
      if(ObjectFind(0, tab_obj) >= 0 && (bool)ObjectGetInteger(0, tab_obj, OBJPROP_STATE) != active)
        {
         ObjectSetInteger(0, tab_obj, OBJPROP_STATE, active);
         changed = true;
        }
      PanelSetSelectable(short_name, true);
     }

   int count = ArraySize(g_panel_items);
   for(int i = 0; i < count; i++)
     {
      int gidx = g_panel_items[i].group_index;
      if(gidx < 0 || gidx >= ArraySize(g_panel_groups))
         continue;
      string name = PanelFullName(g_panel_items[i].name);
      int target_y = PANEL_CONTENT_TOP + g_panel_groups[gidx].current_cy + g_panel_items[i].offset_y;
      bool should_show = (g_panel_items[i].tab == g_panel_tab &&
                          target_y + g_panel_items[i].h <= visible_bottom);
      if(should_show)
        {
         if(target_y != g_panel_items[i].applied_y)
           {
            ObjectSetInteger(0, name, OBJPROP_YDISTANCE, target_y);
            g_panel_items[i].applied_y = target_y;
            changed = true;
           }
         if(!g_panel_items[i].visible)
           {
            ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
            g_panel_items[i].visible = true;
            changed = true;
           }
        }
      else if(g_panel_items[i].visible)
        {
         ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_NO_PERIODS);
         g_panel_items[i].visible = false;
         changed = true;
        }
     }

   if(PanelSyncDockButton())
      changed = true;
   if(force_redraw || changed)
      ChartRedraw(0);
  }

void PanelSelectTab(const int tab)
  {
   if(tab < PANEL_TAB_INICIO || tab >= PANEL_TAB_COUNT)
      return;
   g_panel_tab = tab;
   PanelApplyChrome(true);
  }

void PanelHandleDockButton()
  {
   PanelResetButtonState("DOCK");
   bool show_acoplar = (g_separation_active || ChartGetInteger(0, CHART_IS_DOCKED) == 0);
   if(!show_acoplar)
     {
      // DESACOPLAR: open a separate candle-only chart window inside MT5 and
      // isolate this EA's host window as a boleta-only window inside MT5.
      // The EA instance itself never moves or duplicates.
      string sym = ConfiguredSymbol();
      SymbolSelect(sym, true);
      ResetLastError();
      long new_chart_id = ChartOpen(sym, PERIOD_M5);
      if(new_chart_id == 0)
        {
         int open_error = GetLastError();
         g_panel_action_message = StringFormat("Falha ao abrir gráfico separado no MT5 (erro %d)", open_error);
         PanelSyncDockButton();
         ChartRedraw(0);
         return;
        }
      g_separated_candles_chart_id = new_chart_id;
      PanelSaveAndIsolateHostChart();
      g_separation_active = true;
      ChartSetInteger(0, CHART_BRING_TO_TOP, true);
      PanelApplyDockButtonVisual(true);
      g_panel_action_message = "Boleta em janela própria no MT5 · arranje em Janela > Lado a lado vertical";
      ChartRedraw(0);
      return;
     }

   // ACOPLAR: ensure window is inside MT5, restore candles on host chart and
   // close only the extra candle chart created by DESACOPLAR in this session.
   if(ChartGetInteger(0, CHART_IS_DOCKED) == 0)
      ChartSetInteger(0, CHART_IS_DOCKED, true);
   PanelRestoreHostChart();
   if(g_separated_candles_chart_id > 0 && g_separated_candles_chart_id != ChartID() &&
      ChartSymbol(g_separated_candles_chart_id) != "")
     {
      ChartClose(g_separated_candles_chart_id);
     }
   g_separated_candles_chart_id = 0;
   g_separation_active = false;
   ChartSetInteger(0, CHART_BRING_TO_TOP, true);
   PanelApplyDockButtonVisual(false);
   g_panel_action_message = "Boleta acoplada ao gráfico com candles dentro do MT5";
   ChartRedraw(0);
  }

void PanelBuildContent(const double initial_volume, const int initial_interval_seconds,
                       const int initial_snapshot_window_hours,
                       const string initial_risk_reward, const double stop_distance_points,
                       const double round_trip_cost, const double daily_loss_limit,
                       const bool initial_position_feedback_enabled,
                       const int initial_entry_types_mask)
  {
   ArrayResize(g_panel_groups, 0);
   ArrayResize(g_panel_items, 0);
   g_current_group = -1;
   g_panel_tab = PANEL_TAB_INICIO;

   // Fixed chrome: no scrollbars, wheel handling or viewport offsets.
   PanelEnsureRect("BG", PANEL_X, PANEL_Y, PANEL_W, 555, C'24,30,38', C'72,82,94');
   PanelEnsureLabel("TITLE", 20, 23, "BOLETA ASSISTIDA · MQL5 / BACKEND", clrWhite, 11);
   PanelEnsureButton("DOCK", 368, 20, 138, 22, "DESACOPLAR", C'45,54,66', 9);
   PanelEnsureButton("TAB_INICIO", 20, 48, 158, 26, "Início", C'35,91,130', 9);
   PanelEnsureButton("TAB_CONFIG", 184, 48, 158, 26, "Configurações", C'45,54,66', 9);
   PanelEnsureButton("TAB_AJUDA", 348, 48, 158, 26, "Ajuda", C'45,54,66', 9);

   // Aba Início: 4 cards (groups 0..3).
   PanelAddCard(PANEL_TAB_INICIO, "INICIO_STATUS_SECTION", 4, 134);
   PanelAddLabel(PANEL_TAB_INICIO, "STATUS", 26, 10, "Estado: inicializando", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "STATUS_2", 26, 25, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "SYMBOL", 26, 40, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "POLL", 26, 56, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "POSITION", 26, 71, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "DAILY_PNL", 26, 86, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "DAILY_STATE", 26, 101, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "DAILY_CLOSE", 26, 116, "", clrWhite, 9, 14);

   PanelAddCard(PANEL_TAB_INICIO, "INICIO_HISTORY_SECTION", 140, 46);
   PanelAddLabel(PANEL_TAB_INICIO, "HISTORY_LABEL", 26, 146,
                 "1ª instalação: confira o histórico e confirme:", clrWhite, 9, 14);
   PanelAddButtonField(PANEL_TAB_INICIO, "CONFIRM_HISTORY", 358, 143, 126, 22, "CONFIRMAR", C'150,100,30', 9);
   PanelAddLabel(PANEL_TAB_INICIO, "HISTORY_HINT", 26, 167,
                 "Obrigatório na 1ª instalação; detalhes na aba Ajuda.", C'170,185,200', 9, 14);

   PanelAddCard(PANEL_TAB_INICIO, "RECOMMENDATION_SECTION", 190, 160);
   PanelAddLabel(PANEL_TAB_INICIO, "RECOMMENDATION_HEADER", 26, 196, "RECOMENDAÇÃO", clrLightSkyBlue, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "DECISION", 26, 212, "Decisão: sem sinal", clrLime, 11, 18);
   PanelAddLabel(PANEL_TAB_INICIO, "SCENARIO", 26, 231, "Cenário: aguardando análise", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "REASON_DETAIL", 26, 246, "", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "LEVELS", 26, 263, "Entrada: —  |  SL: —  |  TP: —", clrLightSkyBlue, 10, 16);
   PanelAddLabel(PANEL_TAB_INICIO, "LEVELS_2", 26, 280, "", C'170,190,210', 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "CONFIDENCE", 26, 296, "Confiança: —", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "SOURCES", 26, 312, "Fontes: —", clrWhite, 9, 14);
   PanelAddLabel(PANEL_TAB_INICIO, "SOURCES_2", 26, 327, "", clrWhite, 9, 14);

   PanelAddCard(PANEL_TAB_INICIO, "ACTIONS_SECTION", 354, 118);
   PanelAddLabel(PANEL_TAB_INICIO, "ACTIONS_HEADER", 26, 360, "AÇÕES", clrLightSkyBlue, 9, 14);
   PanelAddButtonField(PANEL_TAB_INICIO, "AUTO", 26, 378, 456, 26, "LIGAR AUTOMAÇÃO", clrMaroon, 10);
   PanelAddButtonField(PANEL_TAB_INICIO, "ANALYZE", 26, 408, 456, 26, "ANÁLISE MANUAL", C'35,91,130', 10);
   PanelAddButtonField(PANEL_TAB_INICIO, "APPLY", 26, 438, 456, 26, "APLICAR ANÁLISE", C'30,115,75', 10);

   // Aba Configurações: 2 cards (groups 4..5). Seven numeric fields at 44 px
   // pitch plus the order-type selector keep 7 fixed cards and no overlap,
   // fitting in full inside a >= 614 px chart window.
   PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_SECTION", 4, 392);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_HEADER", 26, 10,
                 "ANÁLISE, RISCO, TIPOS DE ORDEM E POLLING", clrLightSkyBlue, 9, 14);

   string cfg_labels[7];
   cfg_labels[0] = "RR (1:2 ou 1:3):";
   cfg_labels[1] = "Stop máximo (pontos):";
   cfg_labels[2] = "Custo por contrato (ida e volta):";
   cfg_labels[3] = "Contratos:";
   cfg_labels[4] = "Polling (segundos):";
   cfg_labels[5] = "Perda diária (pontos-contrato):";
   cfg_labels[6] = "Janela de candles (horas):";

   string cfg_names[7];
   cfg_names[0] = "RR";
   cfg_names[1] = "STOP_LOSS";
   cfg_names[2] = "ROUND_TRIP_COST";
   cfg_names[3] = "VOLUME";
   cfg_names[4] = "INTERVAL";
   cfg_names[5] = "DAILY_LOSS";
   cfg_names[6] = "WINDOW_HOURS";

   string cfg_values[7];
   cfg_values[0] = initial_risk_reward;
   cfg_values[1] = DoubleToString(stop_distance_points, 2);
   cfg_values[2] = DoubleToString(round_trip_cost, 2);
   cfg_values[3] = DoubleToString(initial_volume, 2);
   cfg_values[4] = IntegerToString(initial_interval_seconds);
   cfg_values[5] = DoubleToString(daily_loss_limit, 2);
   cfg_values[6] = IntegerToString(initial_snapshot_window_hours);

   string cfg_notes[7];
   cfg_notes[0] = "Relação entre alvo (TP) e stop (SL). Enviada ao backend.";
   cfg_notes[1] = "Distância entrada-SL em pontos de mercado (1 ponto = 1,0 preço).";
   cfg_notes[2] = "Custo total entrada + saída por contrato, na moeda da conta (>= 0).";
   cfg_notes[3] = "Quantidade por ordem; respeita mínimo, máximo e passo do símbolo.";
   cfg_notes[4] = "Inteiro de 30 a 300 s (padrão 60). Local; tick_flow usa mín. 60 s.";
   cfg_notes[5] = "Em pontos-contrato. Atingir cancela pendentes do EA sem fechar posição.";
   cfg_notes[6] = "Inteiro de 24 a 168 h (padrão 24). Local; vai no snapshot M5.";
   for(int i = 0; i < 7; i++)
     {
      int base_cy = 26 + i * 44;
      PanelAddLabel(PANEL_TAB_CONFIG, cfg_names[i] + "_LABEL", 26, base_cy, cfg_labels[i], clrWhite, 9, 14);
      PanelAddEditField(PANEL_TAB_CONFIG, cfg_names[i], 250, base_cy - 3, 130, cfg_values[i]);
      PanelAddLabel(PANEL_TAB_CONFIG, cfg_names[i] + "_NOTE", 26, base_cy + 22, cfg_notes[i], C'170,185,200', 9, 13);
     }

   PanelAddLabel(PANEL_TAB_CONFIG, "ENTRY_TYPE_LABEL", 26, 330,
                 "Tipos de ordem gerados (mínimo 1):", clrWhite, 9, 14);
   PanelAddButtonField(PANEL_TAB_CONFIG, "ENTRY_MARKET", 26, 348, 148, 24, "MERCADO: SIM", C'30,115,75', 9);
   PanelAddButtonField(PANEL_TAB_CONFIG, "ENTRY_LIMIT", 180, 348, 148, 24, "LIMIT: SIM", C'30,115,75', 9);
   PanelAddButtonField(PANEL_TAB_CONFIG, "ENTRY_STOP", 334, 348, 148, 24, "STOP: SIM", C'30,115,75', 9);
   PanelAddLabel(PANEL_TAB_CONFIG, "ENTRY_TYPE_NOTE", 26, 376,
                 "LIMIT = Buy/Sell Limit no recuo · STOP = Buy/Sell Stop no romp.",
                 C'170,185,200', 9, 13);

   PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_INFO_SECTION", 400, 116);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_1", 26, 406,
                 "Alterar risco, janela ou tipos invalida a análise.", C'255,205,120', 9, 15);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_2", 26, 424,
                 "Polling (30–300 s) só muda o timer local do EA.", C'255,205,120', 9, 15);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_3", 26, 442,
                 "Feedback nunca abre nova entrada nem remove SL/TP da posição.", C'170,185,200', 9, 15);
   PanelAddButtonField(PANEL_TAB_CONFIG, "POSITION_FEEDBACK", 26, 464, 456, 26,
                       "FEEDBACK DE POSIÇÃO: DESLIGADO", C'65,70,76', 9);

   // Aba Ajuda: 1 card (group 6) com resumo de uma única tela, sem rolagem.
   g_help_cursor = 8;
   g_help_line_index = 0;
   PanelAddCard(PANEL_TAB_AJUDA, "AJUDA_SECTION", 4, 468);

   PanelAddHelpHeader("O QUE A FERRAMENTA FAZ");
   PanelAddHelpBody("- Backend decide BUY/SELL e tipo permitido (mercado/Limit/Stop).");
   PanelAddHelpBody("- Mercado entra na cotação; Limit/Stop usam gatilho do backend.");
   PanelAddHelpBody("- SL = entrada -/+ stop; TP = entrada +/- RR x stop do gatilho.");
   PanelAddHelpBody("- HTTP síncrono: aguarda o backend por até 30 s (InpHttpTimeoutMs).");

   PanelAddHelpHeader("ABA INÍCIO: BOTÕES E ESTADO");
   PanelAddHelpBody("- LIGAR/DESLIGAR AUTOMAÇÃO: polling de 30 a 300 s; ordem real.");
   PanelAddHelpBody("- ANÁLISE MANUAL: só sem automação; não envia ordem sozinho.");
   PanelAddHelpBody("- APLICAR/FECHAR: age no sinal válido sem automação ligada.");
   PanelAddHelpBody("- CONFIRMAR: libera a trava; automação pode ligar sozinha.");
   PanelAddHelpBody("- Com posição ou ordem pendente, polling pausa.");

   PanelAddHelpHeader("ABA CONFIGURAÇÕES: CAMPOS");
   PanelAddHelpBody("- RR (1:2/1:3) e Stop máximo em pontos de mercado (1 ponto=1,0).");
   PanelAddHelpBody("- Janela 24–168 h, risco ou tipos alterados invalidam sinal.");
   PanelAddHelpBody("- Botões MERCADO/LIMIT/STOP escolhem tipos permitidos (mín. 1).");
   PanelAddHelpBody("- Pendente expira no broker; Feedback revisa só posição aberta.");

   PanelAddHelpHeader("PROPRIEDADES DO EA (ENTRADAS ANTES DE INICIAR)");
   PanelAddHelpBody("- InpBackendUrl (padrão 127.0.0.1:9000): liberar em WebRequest.");
   PanelAddHelpBody("- Ative Negociação algorítmica no terminal, conta e nas entradas.");
   PanelAddHelpBody("- InpLogicalInstrument (WIN/WDO), InpBrokerSymbol, InpMagicNumber.");
   PanelAddHelpBody("- InpDedicatedBoletaWindow=true usa a janela só para a boleta.");

   PanelAddHelpHeader("ABAS E NAVEGAÇÃO");
   PanelAddHelpBody("- Sem rolagem; abas/janela não alteram automação nem ordens.");
   PanelAddHelpBody("- DESACOPLAR: isola boleta e abre candles dentro do MT5.");
   PanelAddHelpBody("- ACOPLAR: reúne tudo; organize com menu Janela lado a lado.");

   PanelAddHelpHeader("SEGURANÇA E ESTADO PERSISTIDO");
   PanelAddHelpBody("- InpUseFixture=true: só demonstração, nunca envia ordem real.");
   PanelAddHelpBody("- Trava diária (ATEA_MKT1) cancela pendentes do EA, não posições.");
   PanelAddHelpBody("- Ordem ambígua, falta de SL/TP ou falha de log bloqueiam entradas.");
   PanelAddHelpBody("- Contrato schema 1.5 (atualize EA e backend); valide em demo.");
  }

void PanelCreate(const double initial_volume, const int initial_interval_seconds,
                 const int initial_snapshot_window_hours, const bool automation_enabled,
                 const string initial_risk_reward, const double stop_distance_points,
                 const double round_trip_cost, const double daily_loss_limit,
                 const bool position_feedback_enabled, const int initial_entry_types_mask)
  {
   // Sweep stale ATEA_* objects restored from chart profiles/templates or left
   // by an abrupt terminal close (including legacy scrollbar objects).
   PanelDeleteAllObjects();
   g_host_props_saved = false;
   g_separation_active = InpDedicatedBoletaWindow;
   g_separated_candles_chart_id = 0;
   g_panel_action_message = "";
   PanelBuildContent(initial_volume, initial_interval_seconds, initial_snapshot_window_hours,
                     initial_risk_reward, stop_distance_points, round_trip_cost, daily_loss_limit,
                     position_feedback_enabled, initial_entry_types_mask);
   PanelSetAutomation(automation_enabled);
   PanelSetPositionFeedback(position_feedback_enabled);
   PanelSetEntryTypes(initial_entry_types_mask);
   PanelApplyDedicatedHostChart();
   PanelApplyChrome(true);
  }

void PanelSetAutomation(const bool enabled)
  {
   string button_name = PanelFullName("AUTO");
   if(ObjectFind(0, button_name) < 0)
      return;
   PanelSetText("AUTO", (enabled ? "DESLIGAR AUTOMAÇÃO" : "LIGAR AUTOMAÇÃO"));
   PanelSetColorProp("AUTO", OBJPROP_BGCOLOR, (enabled ? clrDarkGreen : C'120,45,45'));
   PanelSetSelectable("AUTO", true);
   PanelResetButtonState("AUTO");
  }

void PanelSetPositionFeedback(const bool enabled)
  {
   string button_name = PanelFullName("POSITION_FEEDBACK");
   if(ObjectFind(0, button_name) < 0)
      return;
   PanelSetText("POSITION_FEEDBACK", (enabled ? "FEEDBACK DE POSIÇÃO: LIGADO" : "FEEDBACK DE POSIÇÃO: DESLIGADO"));
   PanelSetColorProp("POSITION_FEEDBACK", OBJPROP_BGCOLOR, (enabled ? C'30,105,85' : C'65,70,76'));
   PanelSetSelectable("POSITION_FEEDBACK", true);
   PanelResetButtonState("POSITION_FEEDBACK");
  }

void PanelSetEntryTypes(const int mask)
  {
   bool market_on = ((mask & ENTRY_TYPE_MASK_MARKET) == ENTRY_TYPE_MASK_MARKET);
   bool limit_on = ((mask & ENTRY_TYPE_MASK_LIMIT) == ENTRY_TYPE_MASK_LIMIT);
   bool stop_on = ((mask & ENTRY_TYPE_MASK_STOP) == ENTRY_TYPE_MASK_STOP);

   PanelSetText("ENTRY_MARKET", (market_on ? "MERCADO: SIM" : "MERCADO: NÃO"));
   PanelSetColorProp("ENTRY_MARKET", OBJPROP_BGCOLOR, (market_on ? C'30,115,75' : C'65,70,76'));
   PanelSetSelectable("ENTRY_MARKET", true);
   PanelResetButtonState("ENTRY_MARKET");

   PanelSetText("ENTRY_LIMIT", (limit_on ? "LIMIT: SIM" : "LIMIT: NÃO"));
   PanelSetColorProp("ENTRY_LIMIT", OBJPROP_BGCOLOR, (limit_on ? C'30,115,75' : C'65,70,76'));
   PanelSetSelectable("ENTRY_LIMIT", true);
   PanelResetButtonState("ENTRY_LIMIT");

   PanelSetText("ENTRY_STOP", (stop_on ? "STOP: SIM" : "STOP: NÃO"));
   PanelSetColorProp("ENTRY_STOP", OBJPROP_BGCOLOR, (stop_on ? C'30,115,75' : C'65,70,76'));
   PanelSetSelectable("ENTRY_STOP", true);
   PanelResetButtonState("ENTRY_STOP");
  }

void PanelSetActionAvailability(const bool analysis_enabled, const bool apply_enabled,
                                const string analysis_text, const string apply_text)
  {
   PanelSetText("ANALYZE", analysis_text);
   PanelSetSelectable("ANALYZE", analysis_enabled);
   PanelSetColorProp("ANALYZE", OBJPROP_BGCOLOR, (analysis_enabled ? C'35,91,130' : C'65,70,76'));
   PanelResetButtonState("ANALYZE");

   PanelSetText("APPLY", apply_text);
   PanelSetSelectable("APPLY", apply_enabled);
   PanelSetColorProp("APPLY", OBJPROP_BGCOLOR, (apply_enabled ? C'30,115,75' : C'65,70,76'));
   PanelResetButtonState("APPLY");
  }

double PanelReadVolume()
  {
   string value = ObjectGetString(0, PanelFullName("VOLUME"), OBJPROP_TEXT);
   return (JsonIsNumberLiteral(value) ? StringToDouble(value) : -1.0);
  }

string PanelReadRiskReward()
  {
   return ObjectGetString(0, PanelFullName("RR"), OBJPROP_TEXT);
  }

double PanelReadStopDistance()
  {
   string value = ObjectGetString(0, PanelFullName("STOP_LOSS"), OBJPROP_TEXT);
   return (JsonIsNumberLiteral(value) ? StringToDouble(value) : -1.0);
  }

double PanelReadRoundTripCost()
  {
   string value = ObjectGetString(0, PanelFullName("ROUND_TRIP_COST"), OBJPROP_TEXT);
   return (JsonIsNumberLiteral(value) ? StringToDouble(value) : -1.0);
  }

double PanelReadDailyLoss()
  {
   string value = ObjectGetString(0, PanelFullName("DAILY_LOSS"), OBJPROP_TEXT);
   return (JsonIsNumberLiteral(value) ? StringToDouble(value) : -1.0);
  }

int PanelReadInterval()
  {
   string value = ObjectGetString(0, PanelFullName("INTERVAL"), OBJPROP_TEXT);
   if(!JsonIsNumberLiteral(value))
      return -1;
   double number = StringToDouble(value);
   if(!MathIsValidNumber(number) || number < 30 || number > 300 || number != MathRound(number))
      return -1;
   return (int)number;
  }

int PanelReadWindowHours()
  {
   string value = ObjectGetString(0, PanelFullName("WINDOW_HOURS"), OBJPROP_TEXT);
   if(!JsonIsNumberLiteral(value))
      return -1;
   double number = StringToDouble(value);
   if(!MathIsValidNumber(number) || number < 24 || number > 168 || number != MathRound(number))
      return -1;
   return (int)number;
  }

bool PanelHandleNavigationEvent(const int id, const long lparam, const double dparam, const string object_name)
  {
   if(id == CHARTEVENT_CHART_CHANGE)
     {
      PanelApplyChrome(false);
      return true;
     }
   if(id == CHARTEVENT_OBJECT_CLICK)
     {
      if(object_name == PanelFullName("TAB_INICIO"))
        {
         PanelSelectTab(PANEL_TAB_INICIO);
         return true;
        }
      if(object_name == PanelFullName("TAB_CONFIG"))
        {
         PanelSelectTab(PANEL_TAB_CONFIG);
         return true;
        }
      if(object_name == PanelFullName("TAB_AJUDA"))
        {
         PanelSelectTab(PANEL_TAB_AJUDA);
         return true;
        }
      if(object_name == PanelFullName("DOCK"))
        {
         PanelHandleDockButton();
         return true;
        }
     }
   return false;
  }

bool PanelHandleChartEvent(const int id, const string object_name, bool &automation_enabled,
                           double &volume, int &interval_seconds, int &snapshot_window_hours,
                           string &risk_reward,
                           double &stop_distance_points, double &round_trip_cost, double &daily_loss_limit,
                           bool &position_feedback_enabled, int &entry_types_mask,
                           bool &entry_types_min_blocked,
                           bool &manual_analysis_requested, bool &manual_apply_requested)
  {
   manual_analysis_requested = false;
   manual_apply_requested = false;
   entry_types_min_blocked = false;
   if(id == CHARTEVENT_OBJECT_CLICK &&
      (object_name == PanelFullName("ENTRY_MARKET") || object_name == PanelFullName("ENTRY_LIMIT") ||
       object_name == PanelFullName("ENTRY_STOP")))
     {
      int bit = ENTRY_TYPE_MASK_MARKET;
      if(object_name == PanelFullName("ENTRY_LIMIT")) bit = ENTRY_TYPE_MASK_LIMIT;
      else if(object_name == PanelFullName("ENTRY_STOP")) bit = ENTRY_TYPE_MASK_STOP;
      int next_mask = entry_types_mask ^ bit;
      if(next_mask == 0)
        {
         // Never allow disabling every order type: keep state, reset visual press.
         entry_types_min_blocked = true;
         PanelSetEntryTypes(entry_types_mask);
         return true;
        }
      entry_types_mask = next_mask;
      PanelSetEntryTypes(entry_types_mask);
      return true;
     }
   if(id == CHARTEVENT_OBJECT_CLICK && object_name == PanelFullName("POSITION_FEEDBACK"))
     {
      position_feedback_enabled = !position_feedback_enabled;
      PanelSetPositionFeedback(position_feedback_enabled);
      return true;
     }
   if(id == CHARTEVENT_OBJECT_CLICK && object_name == PanelFullName("ANALYZE"))
     {
      manual_analysis_requested = true;
      ObjectSetInteger(0, object_name, OBJPROP_STATE, false);
      return true;
     }
   if(id == CHARTEVENT_OBJECT_CLICK && object_name == PanelFullName("APPLY"))
     {
      manual_apply_requested = true;
      ObjectSetInteger(0, object_name, OBJPROP_STATE, false);
      return true;
     }
   if(id == CHARTEVENT_OBJECT_CLICK && object_name == PanelFullName("AUTO"))
     {
      automation_enabled = !automation_enabled;
      PanelSetAutomation(automation_enabled);
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("VOLUME"))
     {
      volume = PanelReadVolume();
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("INTERVAL"))
     {
      interval_seconds = PanelReadInterval();
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("WINDOW_HOURS"))
     {
      snapshot_window_hours = PanelReadWindowHours();
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("RR"))
     {
      risk_reward = PanelReadRiskReward();
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("STOP_LOSS"))
     {
      stop_distance_points = PanelReadStopDistance();
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("ROUND_TRIP_COST"))
     {
      round_trip_cost = PanelReadRoundTripCost();
      return true;
     }
   if(id == CHARTEVENT_OBJECT_ENDEDIT && object_name == PanelFullName("DAILY_LOSS"))
     {
      daily_loss_limit = PanelReadDailyLoss();
      return true;
     }
   return false;
  }

// Preview of the executable plan: entry is the live quote, SL/TP are derived
// from the configured stop distance and RR exactly as the order will be sent.
string PanelLevelsPreview(const string symbol, const AnalysisData &analysis,
                          const double stop_distance_points, const string risk_reward_preference)
  {
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   MqlTick tick;
   if(tick_size <= 0 || !SymbolInfoTick(symbol, tick) || tick.bid <= 0 || tick.ask < tick.bid)
      return "Entrada viva indisponível | SL: — | TP: —";
   bool buy = (analysis.direction == "BUY");
   double entry = (buy ? tick.ask : tick.bid);
   int rr_multiple = (risk_reward_preference == "1:3" ? 3 : 2);
   double sl = 0.0, tp = 0.0, effective = 0.0;
   ExecutionLevels(buy, entry, stop_distance_points, tick_size, rr_multiple, sl, tp, effective);
   if(sl <= 0 || tp <= 0)
      return "Entrada a mercado: — | SL: — | TP: —";
   return StringFormat("Entrada %s | SL %s | TP %s (stop %s, RR %s)",
                       DoubleToString(entry, digits), DoubleToString(sl, digits),
                       DoubleToString(tp, digits), DoubleToString(effective, 2), risk_reward_preference);
  }

string PanelDriftPreview(const string symbol, const AnalysisData &analysis)
  {
   MqlTick tick;
   if(!SymbolInfoTick(symbol, tick) || analysis.reference_price <= 0)
      return "Entrada, SL e TP finais são derivados da cotação viva no envio";
   double entry = (analysis.direction == "BUY" ? tick.ask : tick.bid);
   return StringFormat("Drift entrada viva vs. análise: %+.2f · SL/TP finais só no envio",
                       entry - analysis.reference_price);
  }

// Pending order preview: trigger is the fixed entry_price computed by the
// backend; SL/TP are derived from that trigger (never from the live quote).
string PanelPendingLevelsPreview(const string symbol, const AnalysisData &analysis,
                                 const double stop_distance_points, const string risk_reward_preference)
  {
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tick_size <= 0 || analysis.entry_price <= 0)
      return "Gatilho: — | SL: — | TP: —";
   bool buy = (analysis.direction == "BUY");
   int rr_multiple = (risk_reward_preference == "1:3" ? 3 : 2);
   double sl = 0.0, tp = 0.0, effective = 0.0;
   ExecutionLevels(buy, analysis.entry_price, stop_distance_points, tick_size, rr_multiple, sl, tp, effective);
   if(sl <= 0 || tp <= 0)
      return "Gatilho inválido para SL/TP";
   return StringFormat("Gatilho %s | SL %s | TP %s",
                       DoubleToString(analysis.entry_price, digits),
                       DoubleToString(sl, digits), DoubleToString(tp, digits));
  }

string PanelPendingDistancePreview(const string symbol, const AnalysisData &analysis)
  {
   MqlTick tick;
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   if(!SymbolInfoTick(symbol, tick) || tick.bid <= 0 || tick.ask < tick.bid || analysis.entry_price <= 0)
      return "Ordem pendente: executa somente se o preço atingir o gatilho";
   double live_ref = (analysis.direction == "BUY" ? tick.ask : tick.bid);
   return StringFormat("Pendente · ref viva %s · dist. ao gatilho %+.2f",
                       DoubleToString(live_ref, digits), analysis.entry_price - live_ref);
  }

void PanelUpdate(const string symbol, const string status, const AnalysisData &analysis,
                 const bool automation_enabled, const int interval_seconds, const int snapshot_window_hours,
                 const double volume,
                 const bool position_open, const bool execution_blocked,
                 const double daily_realized, const double daily_floating,
                 const double daily_total, const double daily_limit,
                 const bool daily_blocked, const string daily_close_failure,
                 const bool analysis_in_progress, const bool execution_pending,
                 const bool manual_actions_allowed,
                 const double stop_distance_points, const string risk_reward_preference,
                 const bool history_confirmed, const bool position_feedback_enabled,
                 const string active_order_summary)
  {
   string display_status = status;
   PanelSetText("SYMBOL", LogicalSymbolName() + " → " + symbol + " · M5 · janela " +
                IntegerToString(snapshot_window_hours) + "h · vol " + DoubleToString(volume, 2));
   string decision = "Decisão: sem sinal";
   string levels = "Entrada: —  |  Stop Loss: —  |  Take Profit: —";
   string levels_sub = "Sem plano executável vigente no momento";
   string scenario = "Cenário: aguardando análise";
   string reason_detail = "";
   string confidence = "Confiança: —";
   string sources_full = "Fontes: —";
   if(analysis.valid)
     {
      if(analysis.position_feedback)
        {
         decision = (analysis.close_position ? "Feedback: SAIR da posição (CLOSE)" : "Feedback: MANTER posição (HOLD)");
         if(analysis.close_position)
            levels = "Saída a mercado da posição · ordem sem SL/TP novo";
         else
            levels = "Manter posição com SL/TP atuais · nenhuma ordem";
         levels_sub = "Ref. análise " + DoubleToString(analysis.reference_price, (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS)) +
                      " · preço final só no envio";
         scenario = "Cenário: " + analysis.scenario;
         confidence = "Confiança: " + analysis.confidence + " · expira " + TimeToString(analysis.expires_at, TIME_MINUTES | TIME_SECONDS);
         sources_full = "Fontes: " + analysis.sources_summary;
        }
      else if(analysis.actionable)
        {
         string type_label = analysis.direction + " · mercado";
         if(analysis.entry_type == "LIMIT")
            type_label = (analysis.direction == "BUY" ? "BUY LIMIT" : "SELL LIMIT");
         else if(analysis.entry_type == "STOP")
            type_label = (analysis.direction == "BUY" ? "BUY STOP" : "SELL STOP");
         decision = "Decisão: " + type_label + " · RR " + analysis.risk_reward;
         if(analysis.entry_type == "MARKET")
           {
            levels = PanelLevelsPreview(symbol, analysis, stop_distance_points, risk_reward_preference);
            levels_sub = PanelDriftPreview(symbol, analysis);
           }
         else
           {
            levels = PanelPendingLevelsPreview(symbol, analysis, stop_distance_points, risk_reward_preference);
            levels_sub = PanelPendingDistancePreview(symbol, analysis);
           }
         scenario = "Cenário: " + analysis.scenario;
         confidence = "Confiança: " + analysis.confidence + " · expira " + TimeToString(analysis.expires_at, TIME_MINUTES | TIME_SECONDS);
         sources_full = "Fontes: " + analysis.sources_summary;
        }
      else
        {
         if(StringLen(analysis.reason_code) > 0)
           {
            decision = "Decisão: sem sinal · " + analysis.reason_code;
            string reason_text = "Motivo: " + analysis.reason;
            scenario = StringSubstr(reason_text, 0, 74);
            if(StringLen(reason_text) > 74)
               reason_detail = StringSubstr(reason_text, 74, 74);
           }
         else
           {
            decision = "Decisão: sem sinal · resposta válida do backend";
            scenario = "Cenário: " + analysis.scenario;
           }
         confidence = "Atualizada: " + TimeToString(analysis.created_at, TIME_MINUTES | TIME_SECONDS);
         sources_full = "Fontes: " + analysis.sources_summary;
        }
      if(analysis.fixture)
         display_status = "FIXTURE DE TESTE · sem execução real";
     }
   if(analysis_in_progress)
      display_status = "Análise pendente · aguardando backend";
   else if(execution_pending)
      display_status = "Execução enviada · aguardando confirmação do servidor";
   color decision_color = C'180,190,200';
   if(analysis.valid && analysis.position_feedback)
      decision_color = (analysis.close_position ? C'255,120,100' : C'70,220,135');
   else if(analysis.valid && analysis.actionable)
      decision_color = (analysis.direction == "BUY" ? C'70,220,135' : C'255,105,105');
   else if(analysis.valid)
      decision_color = C'255,196,90';
   color status_color = clrWhite;
   if(analysis_in_progress)
      status_color = C'255,196,90';
   else if(execution_pending)
      status_color = C'120,190,255';
   else if(StringFind(display_status, "expirada") >= 0 || StringFind(display_status, "Expirada") >= 0)
      status_color = C'255,170,80';
   else if(execution_blocked || StringFind(display_status, "falha") >= 0 ||
           StringFind(display_status, "Falha") >= 0 || StringFind(display_status, "bloquead") >= 0 ||
           StringFind(display_status, "Bloquead") >= 0 || StringFind(display_status, "Erro") >= 0)
      status_color = C'255,115,115';
   else if(analysis.valid && !analysis.actionable)
      status_color = C'255,196,90';
   string status_full = "Estado: " + display_status;
   PanelSetColorProp("STATUS", OBJPROP_COLOR, status_color);
   PanelSetColorProp("STATUS_2", OBJPROP_COLOR, status_color);
   PanelSetText("STATUS", StringSubstr(status_full, 0, 74));
   PanelSetText("STATUS_2", (StringLen(status_full) > 74 ? StringSubstr(status_full, 74, 74) : ""));
   PanelSetColorProp("DECISION", OBJPROP_COLOR, decision_color);
   PanelSetText("DECISION", StringSubstr(decision, 0, 72));
   string scenario_full = scenario;
   if(analysis.valid && (analysis.actionable || analysis.position_feedback) && StringLen(scenario_full) > 74)
     {
      reason_detail = StringSubstr(scenario_full, 74, 74);
      scenario_full = StringSubstr(scenario_full, 0, 74);
     }
   else if(StringLen(scenario_full) > 74)
      scenario_full = StringSubstr(scenario_full, 0, 74);
   PanelSetText("SCENARIO", scenario_full);
   PanelSetText("REASON_DETAIL", reason_detail);
   PanelSetText("LEVELS", levels);
   PanelSetText("LEVELS_2", levels_sub);
   PanelSetText("CONFIDENCE", confidence);
   PanelSetText("SOURCES", StringSubstr(sources_full, 0, 74));
   PanelSetText("SOURCES_2", (StringLen(sources_full) > 74 ? StringSubstr(sources_full, 74, 74) : ""));
   bool has_active_pending = (StringLen(active_order_summary) > 0);
   string poll_state = (automation_enabled ? "Automação ativa · polling a cada " + IntegerToString(interval_seconds) + " s" : "Automação desligada");
   if(has_active_pending)
      poll_state = (automation_enabled
                    ? "Polling pausado · ordem pendente ativa no símbolo"
                    : "Automação desligada · há ordem pendente no símbolo");
   else if(position_open)
     {
      if(position_feedback_enabled)
         poll_state = (automation_enabled
                       ? "Feedback de posição ativo · revisa a cada " + IntegerToString(interval_seconds) + " s"
                       : "Feedback ligado · revisão manual com automação desligada");
      else
         poll_state = "Polling pausado · posição aberta no símbolo";
     }
   if(execution_blocked && !position_open)
      poll_state = "Novas entradas bloqueadas · confira o estado e o histórico";
   PanelSetText("POLL", poll_state);
   string position_state = "Sem posição ou ordem ativa no símbolo";
   if(has_active_pending)
      position_state = active_order_summary;
   else if(position_open)
      position_state = (position_feedback_enabled
                        ? "Posição aberta: feedback revisa; nenhuma entrada nova"
                        : "Posição/ordem existente: nenhuma nova entrada será enviada");
   PanelSetText("POSITION", StringSubstr(position_state, 0, 74));
   PanelSetText("DAILY_PNL", StringFormat("Resultado diário realizado: %.2f pontos-contrato", daily_realized));
   PanelSetText("DAILY_STATE", StringFormat("Limite diário %.2f · estado: %s",
                                            daily_limit, (daily_blocked ? "BLOQUEADO" : "normal")));
   string close_state = (daily_blocked ? "Posições/SL-TP preservados · pendentes do EA canceladas" : "");
   PanelSetText("DAILY_CLOSE", close_state);
   PanelSetText("HISTORY_LABEL", (history_confirmed ? "Marco diário/histórico confirmado nesta instância:" :
                                                      "1ª instalação: confira o histórico e confirme:"));
   PanelSetText("HISTORY_HINT", (history_confirmed ? "Trava diária liberada conforme as demais verificações." :
                                                     "Obrigatório na 1ª instalação; detalhes na aba Ajuda."));
   PanelSetColorProp("CONFIRM_HISTORY", OBJPROP_BGCOLOR, (history_confirmed ? C'45,80,62' : C'150,100,30'));
   PanelResetButtonState("CONFIRM_HISTORY");

   bool has_current_actionable = (analysis.valid && analysis.actionable && !analysis.fixture &&
                                  analysis.symbol == symbol && analysis.expires_at > TimeGMT());
   bool has_current_close = (position_open && analysis.valid && analysis.position_feedback &&
                             analysis.close_position && !analysis.fixture &&
                             analysis.symbol == symbol && analysis.expires_at > TimeGMT());
   bool analyze_enabled = manual_actions_allowed && !automation_enabled && !analysis_in_progress &&
                          (!position_open || position_feedback_enabled) &&
                          !execution_pending && !execution_blocked;
   bool apply_enabled = manual_actions_allowed && !automation_enabled && !analysis_in_progress &&
                        !execution_pending && !execution_blocked &&
                        ((has_current_actionable && !position_open) || has_current_close);
   string analyze_text = (analysis_in_progress ? "ANÁLISE EM ANDAMENTO" : "ANÁLISE MANUAL");
   string apply_text = (has_current_actionable && !position_open
                        ? (analysis.entry_type == "MARKET" ? "APLICAR ANÁLISE" : "COLOCAR ORDEM PENDENTE")
                        : "SEM RECOMENDAÇÃO VÁLIDA");
   if(position_open && position_feedback_enabled)
     {
      analyze_text = (analysis_in_progress ? "ANÁLISE EM ANDAMENTO" : "REVISAR POSIÇÃO");
      if(analysis_in_progress)
         apply_text = "AGUARDANDO ANÁLISE";
      else if(has_current_close)
         apply_text = "FECHAR POSIÇÃO";
      else if(analysis.valid && analysis.position_feedback)
         apply_text = "MANTER POSIÇÃO · SEM ORDEM";
      else
         apply_text = "AGUARDAR REVISÃO DE SAÍDA";
     }
   if(automation_enabled) { analyze_text = "DESLIGUE AUTOMAÇÃO"; apply_text = "MODO MANUAL DESATIVADO"; }
   else if(position_open && !position_feedback_enabled) { analyze_text = "EXPOSIÇÃO ATIVA"; apply_text = "EXPOSIÇÃO ATIVA"; }
   else if(execution_pending) { analyze_text = "AGUARDANDO EXECUÇÃO"; apply_text = "AGUARDANDO EXECUÇÃO"; }
   else if(analysis_in_progress) { apply_text = "AGUARDANDO ANÁLISE"; }
   else if(daily_blocked) { analyze_text = "LIMITE DIÁRIO ATINGIDO"; apply_text = "LIMITE DIÁRIO ATINGIDO"; }
   else if(execution_blocked) { analyze_text = "EXECUÇÃO BLOQUEADA"; apply_text = "EXECUÇÃO BLOQUEADA"; }
   else if(!manual_actions_allowed) { analyze_text = "ANÁLISE INDISPONÍVEL"; apply_text = "APLICAÇÃO INDISPONÍVEL"; }
   if(has_active_pending && !position_open)
     {
      analyze_enabled = false;
      apply_enabled = false;
      analyze_text = "ORDEM PENDENTE ATIVA";
      apply_text = "ORDEM PENDENTE ATIVA";
     }
   PanelSetActionAvailability(analyze_enabled, apply_enabled, analyze_text, apply_text);
   PanelSetAutomation(automation_enabled);
   PanelSyncDockButton();
   // No layout pass here: card positions and tab visibility never change in PanelUpdate.
   ChartRedraw(0);
  }

void PanelRemove()
  {
   PanelRestoreHostChart();
   // Extra candle chart opened by DESACOPLAR has no EA and is left open on
   // purpose; never close charts during shutdown.
   g_separated_candles_chart_id = 0;
   g_separation_active = false;
   g_panel_action_message = "";
   PanelDeleteAllObjects();
   ChartRedraw(0);
  }

#endif
