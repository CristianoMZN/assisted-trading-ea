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
#define PANEL_VIEWPORT_TOP 84
#define PANEL_SCROLL_STEP 48

struct PanelLayoutItem
  {
   string name;
   int tab;
   int kind;
   int x;
   int content_y;
   int w;
   int h;
  };

PanelLayoutItem g_panel_items[];
int g_panel_tab = PANEL_TAB_INICIO;
int g_panel_scroll[PANEL_TAB_COUNT] = {0, 0, 0};
int g_panel_content_height[PANEL_TAB_COUNT] = {0, 0, 0};
int g_panel_viewport_height = 480;
int g_help_cursor = 4;
int g_help_line_index = 0;
bool g_saved_mouse_wheel_event = true;
bool g_mouse_wheel_event_saved = false;

int PanelClampInt(const int value, const int minimum, const int maximum)
  {
   if(value < minimum)
      return minimum;
   if(value > maximum)
      return maximum;
   return value;
  }

int PanelMaxOffset(const int tab)
  {
   int content_h = g_panel_content_height[tab];
   return (content_h > g_panel_viewport_height ? content_h - g_panel_viewport_height : 0);
  }

string PanelFullName(const string short_name)
  {
   return PANEL_PREFIX + short_name;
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
   int count = ArraySize(g_panel_items);
   ArrayResize(g_panel_items, count + 1);
   g_panel_items[count].name = short_name;
   g_panel_items[count].tab = tab;
   g_panel_items[count].kind = kind;
   g_panel_items[count].x = x;
   g_panel_items[count].content_y = cy;
   g_panel_items[count].w = w;
   g_panel_items[count].h = h;
   if(cy + h > g_panel_content_height[tab])
      g_panel_content_height[tab] = cy + h;
  }

void PanelAddCard(const int tab, const string short_name, const int cy, const int h)
  {
   PanelEnsureRect(short_name, 16, PANEL_VIEWPORT_TOP + cy, 476, h, C'31,39,49', C'58,68,80');
   PanelRegisterItem(tab, short_name, PANEL_ITEM_RECT, 16, cy, 476, h);
  }

void PanelAddLabel(const int tab, const string short_name, const int x, const int cy, const string text,
                   const color text_color, const int font_size, const int line_h)
  {
   PanelEnsureLabel(short_name, x, PANEL_VIEWPORT_TOP + cy, text, text_color, font_size);
   PanelRegisterItem(tab, short_name, PANEL_ITEM_LABEL, x, cy, 0, line_h);
  }

void PanelAddEditField(const int tab, const string short_name, const int x, const int cy,
                       const int w, const string value)
  {
   PanelEnsureEdit(short_name, x, PANEL_VIEWPORT_TOP + cy, w, value);
   PanelRegisterItem(tab, short_name, PANEL_ITEM_EDIT, x, cy, w, 24);
  }

void PanelAddButtonField(const int tab, const string short_name, const int x, const int cy,
                         const int w, const int h, const string text, const color bg, const int font_size)
  {
   PanelEnsureButton(short_name, x, PANEL_VIEWPORT_TOP + cy, w, h, text, bg, font_size);
   PanelRegisterItem(tab, short_name, PANEL_ITEM_BUTTON, x, cy, w, h);
  }

void PanelAddHelpHeader(const string text)
  {
   g_help_cursor += 8;
   string short_name = "AJUDA_H" + IntegerToString(g_help_line_index++);
   PanelAddLabel(PANEL_TAB_AJUDA, short_name, 26, g_help_cursor, text, clrLightSkyBlue, 10, 17);
   g_help_cursor += 23;
  }

void PanelAddHelpBody(const string text)
  {
   string short_name = "AJUDA_L" + IntegerToString(g_help_line_index++);
   PanelAddLabel(PANEL_TAB_AJUDA, short_name, 26, g_help_cursor, text, C'215,223,232', 9, 15);
   g_help_cursor += 19;
  }

void PanelLayoutItems()
  {
   int scroll = g_panel_scroll[g_panel_tab];
   int viewport_bottom = PANEL_VIEWPORT_TOP + g_panel_viewport_height;
   int count = ArraySize(g_panel_items);
   for(int i = 0; i < count; i++)
     {
      string name = PanelFullName(g_panel_items[i].name);
      if(g_panel_items[i].tab != g_panel_tab || ObjectFind(0, name) < 0)
        {
         if(ObjectFind(0, name) >= 0)
            ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_NO_PERIODS);
         continue;
        }
      int item_top = PANEL_VIEWPORT_TOP + g_panel_items[i].content_y - scroll;
      int item_bottom = item_top + g_panel_items[i].h;
      if(g_panel_items[i].kind == PANEL_ITEM_RECT)
        {
         int vis_top = (item_top < PANEL_VIEWPORT_TOP ? PANEL_VIEWPORT_TOP : item_top);
         int vis_bottom = (item_bottom > viewport_bottom ? viewport_bottom : item_bottom);
         if(vis_bottom > vis_top)
           {
            ObjectSetInteger(0, name, OBJPROP_XDISTANCE, g_panel_items[i].x);
            ObjectSetInteger(0, name, OBJPROP_YDISTANCE, vis_top);
            ObjectSetInteger(0, name, OBJPROP_YSIZE, vis_bottom - vis_top);
            ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
           }
         else
            ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_NO_PERIODS);
         continue;
        }
      if(item_top >= PANEL_VIEWPORT_TOP && item_bottom <= viewport_bottom)
        {
         ObjectSetInteger(0, name, OBJPROP_XDISTANCE, g_panel_items[i].x);
         ObjectSetInteger(0, name, OBJPROP_YDISTANCE, item_top);
         ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
        }
      else
         ObjectSetInteger(0, name, OBJPROP_TIMEFRAMES, OBJ_NO_PERIODS);
     }
  }

void PanelRefreshLayout()
  {
   int chart_height = (int)ChartGetInteger(0, CHART_HEIGHT_IN_PIXELS);
   if(chart_height <= 0)
      chart_height = 600;
   int available = chart_height - PANEL_VIEWPORT_TOP - 24;
   g_panel_viewport_height = PanelClampInt(available, 100, 560);
   int viewport_bottom = PANEL_VIEWPORT_TOP + g_panel_viewport_height;

   int bg_height = (PANEL_VIEWPORT_TOP - PANEL_Y) + g_panel_viewport_height + 14;
   string bg = PanelFullName("BG");
   ObjectSetInteger(0, bg, OBJPROP_XDISTANCE, PANEL_X);
   ObjectSetInteger(0, bg, OBJPROP_YDISTANCE, PANEL_Y);
   ObjectSetInteger(0, bg, OBJPROP_XSIZE, PANEL_W);
   ObjectSetInteger(0, bg, OBJPROP_YSIZE, bg_height);
   ObjectSetInteger(0, bg, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);

   string title = PanelFullName("TITLE");
   ObjectSetInteger(0, title, OBJPROP_XDISTANCE, 20);
   ObjectSetInteger(0, title, OBJPROP_YDISTANCE, 23);
   ObjectSetInteger(0, title, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);

   string tab_names[PANEL_TAB_COUNT] = {"TAB_INICIO", "TAB_CONFIG", "TAB_AJUDA"};
   for(int tab = 0; tab < PANEL_TAB_COUNT; tab++)
     {
      string tab_obj = PanelFullName(tab_names[tab]);
      bool active = (g_panel_tab == tab);
      ObjectSetInteger(0, tab_obj, OBJPROP_XDISTANCE, 20 + tab * 164);
      ObjectSetInteger(0, tab_obj, OBJPROP_YDISTANCE, 48);
      ObjectSetInteger(0, tab_obj, OBJPROP_XSIZE, 158);
      ObjectSetInteger(0, tab_obj, OBJPROP_YSIZE, 26);
      ObjectSetInteger(0, tab_obj, OBJPROP_BGCOLOR, (active ? C'35,91,130' : C'45,54,66'));
      ObjectSetInteger(0, tab_obj, OBJPROP_STATE, active);
      ObjectSetInteger(0, tab_obj, OBJPROP_SELECTABLE, true);
      ObjectSetInteger(0, tab_obj, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);
     }

   int track_top = PANEL_VIEWPORT_TOP + 24;
   int track_height = PanelClampInt(g_panel_viewport_height - 48, 20, 10000);
   int content_h = g_panel_content_height[g_panel_tab];
   int max_offset = PanelMaxOffset(g_panel_tab);
   g_panel_scroll[g_panel_tab] = PanelClampInt(g_panel_scroll[g_panel_tab], 0, max_offset);

   PanelEnsureButton("SCROLL_UP", 494, PANEL_VIEWPORT_TOP, 28, 20, "^", C'65,75,88', 10);
   PanelEnsureButton("SCROLL_DOWN", 494, viewport_bottom - 20, 28, 20, "v", C'65,75,88', 10);
   ObjectSetInteger(0, PanelFullName("SCROLL_UP"), OBJPROP_SELECTABLE, (max_offset > 0));
   ObjectSetInteger(0, PanelFullName("SCROLL_DOWN"), OBJPROP_SELECTABLE, (max_offset > 0));

   string track = PanelFullName("SCROLL_TRACK");
   PanelEnsureRect("SCROLL_TRACK", 500, track_top, 16, track_height, C'28,35,44', C'58,68,80');
   ObjectSetInteger(0, track, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);

   int thumb_h = track_height;
   if(max_offset > 0 && content_h > 0)
      thumb_h = PanelClampInt((int)((long)track_height * (long)g_panel_viewport_height / (long)content_h), 28, track_height);
   int thumb_travel = (track_height > thumb_h ? track_height - thumb_h : 0);
   int thumb_y = track_top + (max_offset > 0 ? (int)((long)g_panel_scroll[g_panel_tab] * (long)thumb_travel / (long)max_offset) : 0);
   string thumb = PanelFullName("SCROLL_THUMB");
   if(ObjectFind(0, thumb) < 0)
      ObjectCreate(0, thumb, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, thumb, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, thumb, OBJPROP_XDISTANCE, 500);
   ObjectSetInteger(0, thumb, OBJPROP_YDISTANCE, thumb_y);
   ObjectSetInteger(0, thumb, OBJPROP_XSIZE, 16);
   ObjectSetInteger(0, thumb, OBJPROP_YSIZE, thumb_h);
   ObjectSetInteger(0, thumb, OBJPROP_BGCOLOR, (max_offset > 0 ? C'105,135,165' : C'45,55,68'));
   ObjectSetInteger(0, thumb, OBJPROP_COLOR, C'120,145,170');
   ObjectSetInteger(0, thumb, OBJPROP_BACK, false);
   ObjectSetInteger(0, thumb, OBJPROP_HIDDEN, true);
   ObjectSetInteger(0, thumb, OBJPROP_SELECTABLE, (max_offset > 0));
   ObjectSetInteger(0, thumb, OBJPROP_TIMEFRAMES, OBJ_ALL_PERIODS);

   PanelLayoutItems();
  }

void PanelSelectTab(const int tab)
  {
   if(tab < PANEL_TAB_INICIO || tab >= PANEL_TAB_COUNT)
      return;
   g_panel_tab = tab;
   PanelRefreshLayout();
   ChartRedraw(0);
  }

void PanelScrollBy(const int delta_px)
  {
   int max_offset = PanelMaxOffset(g_panel_tab);
   g_panel_scroll[g_panel_tab] = PanelClampInt(g_panel_scroll[g_panel_tab] + delta_px, 0, max_offset);
   PanelRefreshLayout();
   ChartRedraw(0);
  }

void PanelBuildContent(const double initial_volume, const int initial_interval_seconds,
                       const string initial_risk_reward, const double stop_distance_points,
                       const double round_trip_cost, const double daily_loss_limit)
  {
   ArrayResize(g_panel_items, 0);
   for(int t = 0; t < PANEL_TAB_COUNT; t++)
      g_panel_content_height[t] = 0;
   g_panel_tab = PANEL_TAB_INICIO;
   for(int t = 0; t < PANEL_TAB_COUNT; t++)
      g_panel_scroll[t] = 0;

   // Fixed chrome created before content so content never renders behind the frame.
   PanelEnsureRect("BG", PANEL_X, PANEL_Y, PANEL_W, 640, C'24,30,38', C'72,82,94');
   PanelEnsureLabel("TITLE", 20, 23, "BOLETA ASSISTIDA · MQL5 / BACKEND", clrWhite, 11);
   PanelEnsureButton("TAB_INICIO", 20, 48, 158, 26, "Início", C'35,91,130', 9);
   PanelEnsureButton("TAB_CONFIG", 184, 48, 158, 26, "Configurações", C'45,54,66', 9);
   PanelEnsureButton("TAB_AJUDA", 348, 48, 158, 26, "Ajuda", C'45,54,66', 9);

   // Aba Início: status e segurança, recomendação e as três ações principais.
   PanelAddCard(PANEL_TAB_INICIO, "INICIO_STATUS_SECTION", 4, 140);
   PanelAddLabel(PANEL_TAB_INICIO, "STATUS", 26, 10, "Estado: inicializando", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "STATUS_2", 26, 26, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "SYMBOL", 26, 42, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "POLL", 26, 60, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "POSITION", 26, 76, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "DAILY_PNL", 26, 94, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "DAILY_STATE", 26, 110, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "DAILY_CLOSE", 26, 126, "", clrWhite, 9, 15);

   PanelAddCard(PANEL_TAB_INICIO, "INICIO_HISTORY_SECTION", 150, 52);
   PanelAddLabel(PANEL_TAB_INICIO, "HISTORY_LABEL", 26, 158,
                 "1ª instalação: confira o histórico e confirme:", clrWhite, 9, 15);
   PanelAddButtonField(PANEL_TAB_INICIO, "CONFIRM_HISTORY", 358, 155, 126, 24, "CONFIRMAR", C'150,100,30', 9);
   PanelAddLabel(PANEL_TAB_INICIO, "HISTORY_HINT", 26, 182,
                 "Obrigatório na 1ª instalação; detalhes na aba Ajuda.", C'170,185,200', 9, 14);

   PanelAddCard(PANEL_TAB_INICIO, "RECOMMENDATION_SECTION", 208, 174);
   PanelAddLabel(PANEL_TAB_INICIO, "RECOMMENDATION_HEADER", 26, 214, "RECOMENDAÇÃO", clrLightSkyBlue, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "DECISION", 26, 232, "Decisão: sem sinal", clrLime, 11, 20);
   PanelAddLabel(PANEL_TAB_INICIO, "SCENARIO", 26, 254, "Cenário: aguardando análise", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "REASON_DETAIL", 26, 270, "", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "LEVELS", 26, 288, "Entrada: —  |  SL: —  |  TP: —", clrLightSkyBlue, 10, 17);
   PanelAddLabel(PANEL_TAB_INICIO, "LEVELS_2", 26, 306, "", C'170,190,210', 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "CONFIDENCE", 26, 324, "Confiança: —", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "SOURCES", 26, 342, "Fontes: —", clrWhite, 9, 15);
   PanelAddLabel(PANEL_TAB_INICIO, "SOURCES_2", 26, 358, "", clrWhite, 9, 15);

   PanelAddCard(PANEL_TAB_INICIO, "ACTIONS_SECTION", 388, 136);
   PanelAddLabel(PANEL_TAB_INICIO, "ACTIONS_HEADER", 26, 394, "AÇÕES", clrLightSkyBlue, 9, 15);
   PanelAddButtonField(PANEL_TAB_INICIO, "AUTO", 26, 414, 456, 30, "LIGAR AUTOMAÇÃO", clrMaroon, 10);
   PanelAddButtonField(PANEL_TAB_INICIO, "ANALYZE", 26, 450, 456, 30, "ANÁLISE MANUAL", C'35,91,130', 10);
   PanelAddButtonField(PANEL_TAB_INICIO, "APPLY", 26, 486, 456, 30, "APLICAR ANÁLISE", C'30,115,75', 10);

   // Aba Configurações: parâmetros enviados à API, polling e perda diária.
   PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_SECTION", 4, 370);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_HEADER", 26, 12,
                 "PARÂMETROS DE ANÁLISE, RISCO E POLLING", clrLightSkyBlue, 9, 15);

   string cfg_labels[6];
   cfg_labels[0] = "RR (1:2 ou 1:3):";
   cfg_labels[1] = "Stop máximo (pontos):";
   cfg_labels[2] = "Custo por contrato (ida e volta):";
   cfg_labels[3] = "Contratos:";
   cfg_labels[4] = "Polling (segundos):";
   cfg_labels[5] = "Perda diária (pontos-contrato):";

   string cfg_names[6];
   cfg_names[0] = "RR";
   cfg_names[1] = "STOP_LOSS";
   cfg_names[2] = "ROUND_TRIP_COST";
   cfg_names[3] = "VOLUME";
   cfg_names[4] = "INTERVAL";
   cfg_names[5] = "DAILY_LOSS";

   string cfg_values[6];
   cfg_values[0] = initial_risk_reward;
   cfg_values[1] = DoubleToString(stop_distance_points, 2);
   cfg_values[2] = DoubleToString(round_trip_cost, 2);
   cfg_values[3] = DoubleToString(initial_volume, 2);
   cfg_values[4] = IntegerToString(initial_interval_seconds);
   cfg_values[5] = DoubleToString(daily_loss_limit, 2);

   string cfg_notes[6];
   cfg_notes[0] = "Relação entre alvo (TP) e stop (SL). Enviada ao backend.";
   cfg_notes[1] = "Distância entrada-SL em pontos de mercado (1 ponto = 1,0 preço).";
   cfg_notes[2] = "Custo total entrada + saída por contrato, na moeda da conta (>= 0).";
   cfg_notes[3] = "Quantidade por ordem; respeita mínimo, máximo e passo do símbolo.";
   cfg_notes[4] = "Inteiro de 30 a 300 s (padrão 60). Local; tick_flow usa mín. 60 s.";
   cfg_notes[5] = "Em pontos-contrato. Atingir desliga automação sem fechar posições.";
   for(int i = 0; i < 6; i++)
     {
      int base_cy = 36 + i * 58;
      PanelAddLabel(PANEL_TAB_CONFIG, cfg_names[i] + "_LABEL", 26, base_cy, cfg_labels[i], clrWhite, 9, 15);
      PanelAddEditField(PANEL_TAB_CONFIG, cfg_names[i], 250, base_cy - 3, 130, cfg_values[i]);
      PanelAddLabel(PANEL_TAB_CONFIG, cfg_names[i] + "_NOTE", 26, base_cy + 24, cfg_notes[i], C'170,185,200', 9, 14);
     }

   PanelAddCard(PANEL_TAB_CONFIG, "CONFIG_INFO_SECTION", 380, 112);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_1", 26, 388,
                 "Alterar RR, stop, custo, contratos ou perda diária invalida a análise", C'255,205,120', 9, 15);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_2", 26, 406,
                 "atual e exige nova análise. Use ponto (.) como separador decimal.", C'255,205,120', 9, 15);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_3", 26, 426,
                 "Polling em segundos altera apenas o timer local do EA.", C'170,185,200', 9, 15);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_4", 26, 444,
                 "URL da API, símbolo do broker e timeout ficam nas propriedades do EA.", C'170,185,200', 9, 15);
   PanelAddLabel(PANEL_TAB_CONFIG, "CONFIG_INFO_5", 26, 462,
                 "Consulte a aba Ajuda para instruções completas de configuração.", C'170,185,200', 9, 15);

   // Aba Ajuda: uso e configuração da ferramenta, rolável.
   g_help_cursor = 4;
   g_help_line_index = 0;
   PanelAddCard(PANEL_TAB_AJUDA, "AJUDA_SECTION", 4, 1460);

   PanelAddHelpHeader("O QUE A FERRAMENTA FAZ");
   PanelAddHelpBody("- O EA consulta POST /v1/analyze no backend local com candles M5, cotação e ticks.");
   PanelAddHelpBody("- O backend decide a direção (BUY/SELL) ou no_signal; ele nunca envia ordens.");
   PanelAddHelpBody("- Toda ordem é enviada pelo MT5/EA a mercado (compra no ask, venda no bid).");
   PanelAddHelpBody("- Entrada, SL e TP são derivados da cotação viva no instante do envio:");
   PanelAddHelpBody("  SL = entrada -/+ distância de stop; TP = entrada +/- RR x distância.");
   PanelAddHelpBody("- Recomendação acionável expira em até 1 minuto (ou antes, se o mercado vencer).");

   PanelAddHelpHeader("ABA INÍCIO: BOTÕES E ESTADO");
   PanelAddHelpBody("- LIGAR AUTOMAÇÃO / DESLIGAR AUTOMAÇÃO: alterna o modo automático.");
   PanelAddHelpBody("  Ligada, consulta a cada intervalo de polling e pode enviar ordem real");
   PanelAddHelpBody("  sem confirmação individual quando houver sinal acionável válido.");
   PanelAddHelpBody("- ANÁLISE MANUAL: só com automação desligada e sem posição/ordem ativa.");
   PanelAddHelpBody("  Consulta o backend e mostra a decisão sem enviar ordem.");
   PanelAddHelpBody("- APLICAR ANÁLISE: só com automação desligada e recomendação acionável");
   PanelAddHelpBody("  ainda vigente. Revalida risco, custo, volume e travas antes de enviar.");
   PanelAddHelpBody("- CONFIRMAR (1ª instalação): registra a conferência do histórico do símbolo");
   PanelAddHelpBody("  e do Magic ID após apuração diária válida. Não prova histórico completo.");
   PanelAddHelpBody("- Posição ou ordem ativa no símbolo pausa o polling e novas entradas.");

   PanelAddHelpHeader("ABA CONFIGURAÇÕES: CAMPOS");
   PanelAddHelpBody("- RR: relação risco-retorno geométrica aceita: 1:2 ou 1:3.");
   PanelAddHelpBody("- Stop máximo (pontos): distância da entrada ao SL em pontos de mercado");
   PanelAddHelpBody("  (1 ponto = 1,0 unidade de preço). O stop é arredondado para baixo ao tick.");
   PanelAddHelpBody("- Custo por contrato (ida e volta): soma de entrada e saída por contrato,");
   PanelAddHelpBody("  na moeda da conta. O custo total considera a quantidade de contratos.");
   PanelAddHelpBody("- Contratos: volume da ordem, respeitando mínimo, máximo e passo do broker.");
   PanelAddHelpBody("- Polling (segundos): inteiro de 30 a 300 (padrão 60). Ajuste local do EA;");
   PanelAddHelpBody("  não é enviado em preferences. O tick_flow cobre no mínimo 60 segundos.");
   PanelAddHelpBody("- Perda diária: limite positivo em pontos-contrato (diferença de preço x");
   PanelAddHelpBody("  volume fechado, sem custos monetários nem lucro/perda aberto).");
   PanelAddHelpBody("- Ao atingir a perda diária, a automação desliga sem fechar posições nem");
   PanelAddHelpBody("  remover SL/TP. A reativação manual usa novo marco; a virada do dia não religa.");
   PanelAddHelpBody("- Use ponto (.) como separador decimal e sem espaços (ex.: 0.5).");
   PanelAddHelpBody("- Mudar RR, stop, custo, contratos ou perda diária invalida a análise atual.");
   PanelAddHelpBody("- A chamada HTTP é síncrona (timeout padrão de 30 s): enquanto aguarda o");
   PanelAddHelpBody("  backend, o intervalo real entre consultas não pode ser menor que a espera.");

   PanelAddHelpHeader("PROPRIEDADES DO EA (ENTRADAS ANTES DE INICIAR)");
   PanelAddHelpBody("- InpBackendUrl: URL completa, terminando em /v1/analyze.");
   PanelAddHelpBody("  Libere a URL em Ferramentas > Opções > Expert Advisors (WebRequest).");
   PanelAddHelpBody("- Ative Negociação algorítmica no terminal, na conta e nas entradas do EA.");
   PanelAddHelpBody("- InpLogicalInstrument (WIN/WDO) e InpBrokerSymbol (símbolo; vazio = gráfico).");
   PanelAddHelpBody("- InpSnapshotWindowHours (24 a 168), InpHttpTimeoutMs (250 a 30000 ms),");
   PanelAddHelpBody("  InpMagicNumber (Magic ID) e InpDeviationPoints (desvio em pontos MT5).");
   PanelAddHelpBody("- Os 6 campos da aba Configurações também têm input inicial correspondente:");
   PanelAddHelpBody("  InpRiskRewardPreference, InpStopDistancePoints, InpRoundTripCostPerContract,");
   PanelAddHelpBody("  InpInitialContracts, InpPollingIntervalSeconds e InpDailyLossLimit.");
   PanelAddHelpBody("- InpUseFixture=true é só demonstração: não chama backend nem envia ordens.");

   PanelAddHelpHeader("ROLAGEM E NAVEGAÇÃO");
   PanelAddHelpBody("- Role o conteúdo da aba com a roda do mouse sobre a boleta, pelos botões");
   PanelAddHelpBody("  ^ / v, clicando na barra lateral ou arrastando o polegar da barra.");
   PanelAddHelpBody("- Cada aba guarda sua própria posição de rolagem.");
   PanelAddHelpBody("- A altura visível acompanha a janela do gráfico: redimensione sem perder o fim.");
   PanelAddHelpBody("- Trocar de aba ou rolar não confirma histórico, não analisa e não envia ordens.");

   PanelAddHelpHeader("SEGURANÇA E ESTADO PERSISTIDO");
   PanelAddHelpBody("- Na 1ª instalação, confira o histórico no terminal e clique em CONFIRMAR.");
   PanelAddHelpBody("  A automação pode ligar sozinha após a confirmação se AUTO_START_ENABLED=true.");
   PanelAddHelpBody("- O estado diário fica em variáveis globais ATEA_MKT1 do terminal.");
   PanelAddHelpBody("- Execução ambígua, posição sem SL/TP confirmado ou falha no log local");
   PanelAddHelpBody("  bloqueiam novas operações e exigem conferência antes de reiniciar.");
   PanelAddHelpBody("- Atualize EA e backend juntos: ambos usam o contrato schema_version 1.5.");
   PanelAddHelpBody("- Estes fontes precisam ser compilados e validados no seu MetaEditor/MT5.");

   // Ajusta o cartão de fundo da Ajuda exatamente ao conteúdo gerado.
   g_panel_content_height[PANEL_TAB_AJUDA] = g_help_cursor + 16;
   for(int i = 0; i < ArraySize(g_panel_items); i++)
      if(g_panel_items[i].tab == PANEL_TAB_AJUDA && g_panel_items[i].kind == PANEL_ITEM_RECT &&
         g_panel_items[i].name == "AJUDA_SECTION")
         g_panel_items[i].h = g_help_cursor;

   for(int t = 0; t < PANEL_TAB_COUNT; t++)
      g_panel_content_height[t] += 12;
  }

void PanelCreate(const double initial_volume, const int initial_interval_seconds, const bool automation_enabled,
                 const string initial_risk_reward, const double stop_distance_points,
                 const double round_trip_cost, const double daily_loss_limit)
  {
   if(!g_mouse_wheel_event_saved)
     {
      g_saved_mouse_wheel_event = (ChartGetInteger(0, CHART_EVENT_MOUSE_WHEEL) != 0);
      g_mouse_wheel_event_saved = true;
     }
   ChartSetInteger(0, CHART_EVENT_MOUSE_WHEEL, true);

   PanelBuildContent(initial_volume, initial_interval_seconds, initial_risk_reward,
                     stop_distance_points, round_trip_cost, daily_loss_limit);
   PanelRefreshLayout();
   PanelSetAutomation(automation_enabled);
   ChartRedraw(0);
  }

void PanelSetAutomation(const bool enabled)
  {
   string button_name = PanelFullName("AUTO");
   if(ObjectFind(0, button_name) < 0)
      return;
   ObjectSetString(0, button_name, OBJPROP_TEXT, (enabled ? "DESLIGAR AUTOMAÇÃO" : "LIGAR AUTOMAÇÃO"));
   ObjectSetInteger(0, button_name, OBJPROP_BGCOLOR, (enabled ? clrDarkGreen : C'120,45,45'));
   ObjectSetInteger(0, button_name, OBJPROP_SELECTABLE, true);
   ObjectSetInteger(0, button_name, OBJPROP_STATE, false);
  }

void PanelSetActionAvailability(const bool analysis_enabled, const bool apply_enabled,
                                const string analysis_text, const string apply_text)
  {
   string analyze_name = PanelFullName("ANALYZE");
   string apply_name = PanelFullName("APPLY");
   if(ObjectFind(0, analyze_name) >= 0)
     {
      ObjectSetString(0, analyze_name, OBJPROP_TEXT, analysis_text);
      ObjectSetInteger(0, analyze_name, OBJPROP_SELECTABLE, analysis_enabled);
      ObjectSetInteger(0, analyze_name, OBJPROP_BGCOLOR, (analysis_enabled ? C'35,91,130' : C'65,70,76'));
      ObjectSetInteger(0, analyze_name, OBJPROP_STATE, false);
     }
   if(ObjectFind(0, apply_name) >= 0)
     {
      ObjectSetString(0, apply_name, OBJPROP_TEXT, apply_text);
      ObjectSetInteger(0, apply_name, OBJPROP_SELECTABLE, apply_enabled);
      ObjectSetInteger(0, apply_name, OBJPROP_BGCOLOR, (apply_enabled ? C'30,115,75' : C'65,70,76'));
      ObjectSetInteger(0, apply_name, OBJPROP_STATE, false);
     }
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

bool PanelHandleNavigationEvent(const int id, const long lparam, const double dparam, const string object_name)
  {
   if(id == CHARTEVENT_CHART_CHANGE)
     {
      PanelRefreshLayout();
      ChartRedraw(0);
      return true;
     }
   if(id == CHARTEVENT_MOUSE_WHEEL)
     {
      int x_cursor = (int)(short)lparam;
      int y_cursor = (int)(short)(lparam >> 16);
      int viewport_bottom = PANEL_VIEWPORT_TOP + g_panel_viewport_height;
      if(x_cursor < PANEL_X || x_cursor > PANEL_X + PANEL_W ||
         y_cursor < PANEL_VIEWPORT_TOP || y_cursor > viewport_bottom)
         return false;
      int delta = (int)dparam;
      if(delta != 0)
         PanelScrollBy((delta > 0 ? -PANEL_SCROLL_STEP : PANEL_SCROLL_STEP));
      return true;
     }
   if(id == CHARTEVENT_OBJECT_DRAG && object_name == PanelFullName("SCROLL_THUMB"))
     {
      int track_top = PANEL_VIEWPORT_TOP + 24;
      int track_height = PanelClampInt(g_panel_viewport_height - 48, 20, 10000);
      int thumb_h = (int)ObjectGetInteger(0, object_name, OBJPROP_YSIZE);
      int thumb_travel = track_height - thumb_h;
      int max_offset = PanelMaxOffset(g_panel_tab);
      if(max_offset > 0 && thumb_travel > 0)
        {
         int new_y = (int)ObjectGetInteger(0, object_name, OBJPROP_YDISTANCE) - track_top;
         new_y = PanelClampInt(new_y, 0, thumb_travel);
         g_panel_scroll[g_panel_tab] = (int)((long)new_y * (long)max_offset / (long)thumb_travel);
        }
      ObjectSetInteger(0, object_name, OBJPROP_SELECTED, false);
      PanelRefreshLayout();
      ChartRedraw(0);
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
      if(object_name == PanelFullName("SCROLL_UP"))
        {
         ObjectSetInteger(0, object_name, OBJPROP_STATE, false);
         PanelScrollBy(-PANEL_SCROLL_STEP);
         return true;
        }
      if(object_name == PanelFullName("SCROLL_DOWN"))
        {
         ObjectSetInteger(0, object_name, OBJPROP_STATE, false);
         PanelScrollBy(PANEL_SCROLL_STEP);
         return true;
        }
      if(object_name == PanelFullName("SCROLL_TRACK"))
        {
         string thumb = PanelFullName("SCROLL_THUMB");
         int thumb_middle = (int)ObjectGetInteger(0, thumb, OBJPROP_YDISTANCE) +
                            (int)ObjectGetInteger(0, thumb, OBJPROP_YSIZE) / 2;
         int direction = ((int)dparam < thumb_middle ? -1 : 1);
         PanelScrollBy(direction * (g_panel_viewport_height / 2));
         return true;
        }
     }
   return false;
  }

bool PanelHandleChartEvent(const int id, const string object_name, bool &automation_enabled,
                           double &volume, int &interval_seconds, string &risk_reward,
                           double &stop_distance_points, double &round_trip_cost, double &daily_loss_limit,
                           bool &manual_analysis_requested, bool &manual_apply_requested)
  {
   manual_analysis_requested = false;
   manual_apply_requested = false;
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

void PanelUpdate(const string symbol, const string status, const AnalysisData &analysis,
                 const bool automation_enabled, const int interval_seconds, const double volume,
                 const bool position_open, const bool execution_blocked,
                 const double daily_realized, const double daily_floating,
                 const double daily_total, const double daily_limit,
                 const bool daily_blocked, const string daily_close_failure,
                 const bool analysis_in_progress, const bool execution_pending,
                 const bool manual_actions_allowed,
                 const double stop_distance_points, const string risk_reward_preference,
                 const bool history_confirmed)
  {
   string display_status = status;
   ObjectSetString(0, PanelFullName("SYMBOL"), OBJPROP_TEXT,
                   LogicalSymbolName() + " → " + symbol + " · M5 · janela " +
                   IntegerToString(InpSnapshotWindowHours) + "h · vol " + DoubleToString(volume, 2));
   string decision = "Decisão: sem sinal";
   string levels = "Entrada: —  |  Stop Loss: —  |  Take Profit: —";
   string levels_sub = "Sem plano executável vigente no momento";
   string scenario = "Cenário: aguardando análise";
   string reason_detail = "";
   string confidence = "Confiança: —";
   string sources_full = "Fontes: —";
   if(analysis.valid)
     {
      if(analysis.actionable)
        {
         decision = "Decisão: " + analysis.direction + " · mercado · RR " + analysis.risk_reward;
         levels = PanelLevelsPreview(symbol, analysis, stop_distance_points, risk_reward_preference);
         levels_sub = PanelDriftPreview(symbol, analysis);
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
   if(analysis.valid && analysis.actionable)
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
   ObjectSetInteger(0, PanelFullName("STATUS"), OBJPROP_COLOR, status_color);
   ObjectSetInteger(0, PanelFullName("STATUS_2"), OBJPROP_COLOR, status_color);
   ObjectSetString(0, PanelFullName("STATUS"), OBJPROP_TEXT, StringSubstr(status_full, 0, 74));
   ObjectSetString(0, PanelFullName("STATUS_2"), OBJPROP_TEXT,
                   (StringLen(status_full) > 74 ? StringSubstr(status_full, 74, 74) : ""));
   ObjectSetInteger(0, PanelFullName("DECISION"), OBJPROP_COLOR, decision_color);
   ObjectSetString(0, PanelFullName("DECISION"), OBJPROP_TEXT, StringSubstr(decision, 0, 72));
   string scenario_full = scenario;
   if(analysis.valid && analysis.actionable && StringLen(scenario_full) > 74)
     {
      reason_detail = StringSubstr(scenario_full, 74, 74);
      scenario_full = StringSubstr(scenario_full, 0, 74);
     }
   else if(StringLen(scenario_full) > 74)
      scenario_full = StringSubstr(scenario_full, 0, 74);
   ObjectSetString(0, PanelFullName("SCENARIO"), OBJPROP_TEXT, scenario_full);
   ObjectSetString(0, PanelFullName("REASON_DETAIL"), OBJPROP_TEXT, reason_detail);
   ObjectSetString(0, PanelFullName("LEVELS"), OBJPROP_TEXT, levels);
   ObjectSetString(0, PanelFullName("LEVELS_2"), OBJPROP_TEXT, levels_sub);
   ObjectSetString(0, PanelFullName("CONFIDENCE"), OBJPROP_TEXT, confidence);
   ObjectSetString(0, PanelFullName("SOURCES"), OBJPROP_TEXT, StringSubstr(sources_full, 0, 74));
   ObjectSetString(0, PanelFullName("SOURCES_2"), OBJPROP_TEXT,
                   (StringLen(sources_full) > 74 ? StringSubstr(sources_full, 74, 74) : ""));
   string poll_state = (automation_enabled ? "Automação ativa · polling a cada " + IntegerToString(interval_seconds) + " s" : "Automação desligada");
   if(position_open)
      poll_state = "Polling pausado · posição aberta no símbolo";
   if(execution_blocked && !position_open)
      poll_state = "Novas entradas bloqueadas · confira o estado e o histórico";
   ObjectSetString(0, PanelFullName("POLL"), OBJPROP_TEXT, poll_state);
   ObjectSetString(0, PanelFullName("POSITION"), OBJPROP_TEXT, position_open ? "Posição/ordem existente: nenhuma nova entrada será enviada" : "Sem posição ou ordem ativa no símbolo");
   ObjectSetString(0, PanelFullName("DAILY_PNL"), OBJPROP_TEXT,
                   StringFormat("Resultado diário realizado: %.2f pontos-contrato", daily_realized));
   ObjectSetString(0, PanelFullName("DAILY_STATE"), OBJPROP_TEXT,
                   StringFormat("Limite diário %.2f · estado: %s",
                                daily_limit, (daily_blocked ? "BLOQUEADO" : "normal")));
   string close_state = (daily_blocked ? "Posições e proteções existentes preservadas" : "");
   ObjectSetString(0, PanelFullName("DAILY_CLOSE"), OBJPROP_TEXT, close_state);
   ObjectSetString(0, PanelFullName("HISTORY_LABEL"), OBJPROP_TEXT,
                   (history_confirmed ? "Marco diário/histórico confirmado nesta instância:" :
                                        "1ª instalação: confira o histórico e confirme:"));
   ObjectSetString(0, PanelFullName("HISTORY_HINT"), OBJPROP_TEXT,
                   (history_confirmed ? "Trava diária liberada conforme as demais verificações." :
                                        "Obrigatório na 1ª instalação; detalhes na aba Ajuda."));
   ObjectSetInteger(0, PanelFullName("CONFIRM_HISTORY"), OBJPROP_BGCOLOR,
                    (history_confirmed ? C'45,80,62' : C'150,100,30'));
   ObjectSetInteger(0, PanelFullName("CONFIRM_HISTORY"), OBJPROP_STATE, false);

   bool has_current_actionable = (analysis.valid && analysis.actionable && !analysis.fixture &&
                                  analysis.symbol == symbol && analysis.expires_at > TimeGMT());
   bool analyze_enabled = manual_actions_allowed && !automation_enabled && !analysis_in_progress &&
                          !position_open && !execution_pending && !execution_blocked;
   bool apply_enabled = manual_actions_allowed && !automation_enabled && !analysis_in_progress &&
                        !position_open && !execution_pending &&
                        !execution_blocked && has_current_actionable;
   string analyze_text = (analysis_in_progress ? "ANÁLISE EM ANDAMENTO" : "ANÁLISE MANUAL");
   string apply_text = (has_current_actionable ? "APLICAR ANÁLISE" : "SEM RECOMENDAÇÃO VÁLIDA");
   if(automation_enabled) { analyze_text = "DESLIGUE AUTOMAÇÃO"; apply_text = "MODO MANUAL DESATIVADO"; }
   else if(position_open) { analyze_text = "EXPOSIÇÃO ATIVA"; apply_text = "EXPOSIÇÃO ATIVA"; }
   else if(execution_pending) { analyze_text = "AGUARDANDO EXECUÇÃO"; apply_text = "AGUARDANDO EXECUÇÃO"; }
   else if(analysis_in_progress) { apply_text = "AGUARDANDO ANÁLISE"; }
   else if(daily_blocked) { analyze_text = "LIMITE DIÁRIO ATINGIDO"; apply_text = "LIMITE DIÁRIO ATINGIDO"; }
   else if(execution_blocked) { analyze_text = "EXECUÇÃO BLOQUEADA"; apply_text = "EXECUÇÃO BLOQUEADA"; }
   else if(!manual_actions_allowed) { analyze_text = "ANÁLISE INDISPONÍVEL"; apply_text = "APLICAÇÃO INDISPONÍVEL"; }
   PanelSetActionAvailability(analyze_enabled, apply_enabled, analyze_text, apply_text);
   PanelSetAutomation(automation_enabled);
   PanelLayoutItems();
   ChartRedraw(0);
  }

void PanelRemove()
  {
   if(g_mouse_wheel_event_saved)
     {
      ChartSetInteger(0, CHART_EVENT_MOUSE_WHEEL, g_saved_mouse_wheel_event);
      g_mouse_wheel_event_saved = false;
     }
   for(int i = ObjectsTotal(0) - 1; i >= 0; i--)
     {
      string name = ObjectName(0, i);
      if(StringFind(name, PANEL_PREFIX) == 0)
         ObjectDelete(0, name);
     }
   ChartRedraw(0);
  }

#endif
