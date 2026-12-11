# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import datetime as dt
from datetime import datetime as dtdt
from chinese_calendar import is_workday
import calendar

def getTradeTime(day):
    t1 = dtdt.strptime(day + "093000",'%Y%m%d%H%M%S')
    t2 = dtdt.strptime(day + "113000",'%Y%m%d%H%M%S')
    t3 = dtdt.strptime(day + "130000",'%Y%m%d%H%M%S')
    t4 = dtdt.strptime(day + "150000",'%Y%m%d%H%M%S')
    timeList = []
    while(t1 <= t2):
        timeList.append(t1)
        t1 = t1 + dt.timedelta(minutes=1)
    while(t3 <= t4):
        timeList.append(t3)
        t3 = t3 + dt.timedelta(minutes=1)
    return timeList

def getDayList(startDay, endDay):
    t1 = dtdt.strptime(startDay, '%Y%m%d')
    t2 = dtdt.strptime(endDay, '%Y%m%d')
    dayList = []
    while (t1 <= t2):
        dayList.append(t1.strftime("%Y%m%d"))
        t1 = (t1 + dt.timedelta(days=1))
    return dayList

def isWorkdays(day):
    d = day.date()
    isWorkDay = is_workday(d)
    weekday = d.weekday()
    isWeekEnd = weekday == 5 or weekday == 6
    return isWorkDay and not isWeekEnd

def getDayListByMonth(month):
    startDay = month + "01"
    endDay = month + str(calendar.monthrange(int(month[0:4]), int(month[4:6]))[1])

    t1 = dtdt.strptime(startDay, '%Y%m%d')
    t2 = dtdt.strptime(endDay, '%Y%m%d')
    timeList = []
    while (t1 <= t2):
        if isWorkdays(t1):
            timeList.append(t1.strftime("%Y%m%d"))
        t1 = (t1 + dt.timedelta(days=1))
    return timeList