#ifndef ASSISTED_TRADING_DAILY_RISK_MQH
#define ASSISTED_TRADING_DAILY_RISK_MQH

#include "DailyMath.mqh"

datetime TradingDayStart()
  {
   datetime server_now = TimeTradeServer();
   if(server_now <= 0)
      return 0;
   MqlDateTime parts;
   TimeToStruct(server_now, parts);
   parts.hour = 0;
   parts.min = 0;
   parts.sec = 0;
   return StructToTime(parts);
  }

struct DailyPosition
  {
   ulong id;
   ulong entry_order;
   int direction;
   double volume;
   double average;
  };

bool CalculateDailyPnl(const string symbol, const ulong magic, double &realized, double &floating,
                         double &total, string &error)
  {
   realized = 0.0;
   floating = 0.0;
   total = 0.0;
   error = "";
   datetime day_start = TradingDayStart();
   datetime server_now = TimeTradeServer();
   if(day_start <= 0 || server_now < day_start)
     {
      error = "Horário do servidor indisponível para apuração diária";
      return false;
     }
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   if(point <= 0 || !MathIsValidNumber(point))
     {
      error = "Ponto do símbolo indisponível para apuração diária";
      return false;
     }
   if(!HistorySelect(0, server_now))
     {
      error = StringFormat("Não foi possível selecionar histórico diário (%d)", GetLastError());
      return false;
     }
   int deals = HistoryDealsTotal();
   DailyPosition positions[];
   for(int i = 0; i < deals; i++)
     {
      ulong ticket = HistoryDealGetTicket(i);
      if(ticket == 0)
        {
         error = "Histórico de negócios incompleto";
         return false;
        }
      if(HistoryDealGetString(ticket, DEAL_SYMBOL) != symbol)
         continue;
      long type = HistoryDealGetInteger(ticket, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL)
         continue;
      ulong id = (ulong)HistoryDealGetInteger(ticket, DEAL_POSITION_ID);
      long entry = HistoryDealGetInteger(ticket, DEAL_ENTRY);
      ulong deal_magic = (ulong)HistoryDealGetInteger(ticket, DEAL_MAGIC);
      int index = -1;
      for(int j = 0; j < ArraySize(positions); j++)
         if(positions[j].id == id) { index = j; break; }
      if(index < 0)
        {
         if(deal_magic != magic)
            continue;
         if(id == 0 || entry != DEAL_ENTRY_IN)
           {
            error = "Histórico de entrada da posição gerenciada indisponível";
            return false;
           }
         index = ArraySize(positions);
         if(ArrayResize(positions, index + 1) != index + 1)
           {
            error = "Não foi possível alocar estado para apuração diária";
            return false;
           }
         positions[index].id = id;
         positions[index].entry_order = (ulong)HistoryDealGetInteger(ticket, DEAL_ORDER);
         positions[index].direction = (type == DEAL_TYPE_BUY ? 1 : -1);
         positions[index].volume = 0;
         positions[index].average = 0;
        }
      double volume = HistoryDealGetDouble(ticket, DEAL_VOLUME);
      double price = HistoryDealGetDouble(ticket, DEAL_PRICE);
      if(!MathIsValidNumber(volume) || volume <= 0 || !MathIsValidNumber(price) || price <= 0)
        {
         error = "Preço ou volume de negócio inválido";
         return false;
        }
      if(entry == DEAL_ENTRY_IN)
        {
         if(deal_magic != magic || (ulong)HistoryDealGetInteger(ticket, DEAL_ORDER) != positions[index].entry_order ||
            (type == DEAL_TYPE_BUY ? 1 : -1) != positions[index].direction)
           {
            error = "Aumento ou intervenção externa na posição requer conferência";
            return false;
           }
         double combined = positions[index].volume + volume;
         positions[index].average = DailyAverageAfterFill(positions[index].average, positions[index].volume,
                                                         price, volume);
         positions[index].volume = combined;
        }
      else if(entry == DEAL_ENTRY_OUT)
        {
         if(positions[index].volume + 0.00000001 < volume ||
            (type == DEAL_TYPE_BUY ? 1 : -1) == positions[index].direction)
           {
            error = "Fechamento inconsistente com o histórico da posição";
            return false;
           }
         if((datetime)HistoryDealGetInteger(ticket, DEAL_TIME) >= day_start)
            realized += DailyClosedPoints(positions[index].direction, positions[index].average, price, point, volume);
         positions[index].volume -= volume;
        }
      else
        {
         error = "Reversão ou fechamento especial requer conferência";
         return false;
        }
     }
   for(int i = 0; i < PositionsTotal(); i++)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0)
        {
         error = "Não foi possível consultar uma posição aberta";
         return false;
        }
      if(PositionGetString(POSITION_SYMBOL) != symbol ||
         (ulong)PositionGetInteger(POSITION_MAGIC) != magic)
         continue;
      ulong id = (ulong)PositionGetInteger(POSITION_IDENTIFIER);
      bool matched = false;
      for(int j = 0; j < ArraySize(positions); j++)
        {
         if(positions[j].id == id &&
            MathAbs(positions[j].volume - PositionGetDouble(POSITION_VOLUME)) < 0.00000001)
            matched = true;
        }
      if(!matched)
        {
         error = "Posição aberta não corresponde ao histórico disponível";
         return false;
        }
     }
   // A missing closing deal must not make the next polling cycle appear safe.
   for(int i = 0; i < ArraySize(positions); i++)
     {
      if(positions[i].volume <= 0.00000001)
         continue;
      bool matched = false;
      for(int j = 0; j < PositionsTotal(); j++)
        {
         ulong ticket = PositionGetTicket(j);
         if(ticket == 0)
           {
            error = "Não foi possível consultar uma posição aberta";
            return false;
           }
         if(PositionGetString(POSITION_SYMBOL) == symbol &&
            (ulong)PositionGetInteger(POSITION_MAGIC) == magic &&
            (ulong)PositionGetInteger(POSITION_IDENTIFIER) == positions[i].id &&
            MathAbs(positions[i].volume - PositionGetDouble(POSITION_VOLUME)) < 0.00000001)
            matched = true;
        }
      if(!matched)
        {
         error = "Histórico indica posição aberta não encontrada; confira os fechamentos";
         return false;
        }
     }
   total = realized;
   return MathIsValidNumber(realized) && MathIsValidNumber(floating) && MathIsValidNumber(total);
  }

#endif
