#!/usr/bin/env python
#-*- coding: utf-8 -*- 

# GIMP plugin to cleanup tool settings files

# (c) Ofnuts 2019
#
#   History:
#
#   v0.0: 2013-05-19: Initial version
#   v0.1: 2019-09-04: Rename, repackage, adapt to 2.10, overwrite log file
#
#   This program is free software; you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation; either version 2 of the License, or
#   (at your option) any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License
#   along with this program; if not, write to the Free Software
#   Foundation, Inc., 59 Temple Place - Suite 330, Boston, MA 02111-1307, USA.

from gimpfu import *
import re,os,sys,glob,ConfigParser
from datetime import datetime,timedelta

# For 2.8.2 Linux
datedItemPatternLong=re.compile(r'\(\S+ "(\d\d\d\d)-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)"')
# For 2.8.4 Windows
datedItemPatternShort=re.compile(r'\(\S+ "(\d\d\d\d)-(\d\d)-(\d\d).*"')

# Itel separator is a '\n' when it is followed by '(Gimp' (regex look-ahead)
itemSeparator='\n(?=\(Gimp)'

execName=os.path.splitext(os.path.basename(sys.argv[0]))[0]
if gimp.version>=(2,10,0):
    settingsDir=gimp.directory+'/filters/'
else:
    settingsDir=gimp.directory+'/tool-options/'
iniFileName=settingsDir+execName+'.ini'
logFileName=settingsDir+execName+'.log'


settingsFilesPattern=settingsDir+'*.settings'

logFile=open(logFileName,'a')

def log(s):
    print(s)
    logFile.write(s+'\n')
    logFile.flush()
        
def longTimeStamp(s):
    match=datedItemPatternLong.match(s)
    if not match:
        return None
    year,month,day,hour,min,sec=match.group(1,2,3,4,5,6)
    return datetime(int(year),int(month),int(day),int(hour),int(min),int(sec))

def shortTimeStamp(s):
    match=datedItemPatternShort.match(s)
    if not match:
        return None
    year,month,day=match.group(1,2,3)
    return datetime(int(year),int(month),int(day),23,59,59)

def cleanSettings(fileName,config):    

    baseName=os.path.basename(fileName)
    if not config.has_section(baseName):
        log('%s: No configuration found, skipped' % fileName)
        return
    maxAge=config.get(baseName,'max_age')
    maxCount=config.get(baseName,'max_count')
    log('%s: executing cleanup with maxAge: %s and maxCount: %s ' % (fileName,maxAge,maxCount))

    file=None
    data=None
    try:
        file=open(fileName,"r")
        data=file.read()
    except Exception as e:
        log('%s: *** cannot read file: %s' % (fileName,e))
    finally:
        if file:
            file.close()
    if not data:
        return
    
    log('%s: file read OK' % fileName)
    
    data=re.sub(r'# settings\s*','\n',data)
    data=re.sub(r'\s*# end of settings\s*','',data)
    items=re.split(itemSeparator,data)[1:]
    log('%s: %d items found' % (fileName,len(items)))
    
    datedItems=[]
    namedItems=[]
    now=datetime.now()
    maxAgeSecs=float(maxAge)*3600*24
    maxCount=int(maxCount)
    tooOld=0
    for item in items:
        log('%s: Checking timestamp of "%s"' % (fileName,item.split('\n')[0][1:]))
        timestamp=longTimeStamp(item)
        if not timestamp:
            timestamp=shortTimeStamp(item)
        if timestamp:
            timedelta=now-timestamp
            age=timedelta.seconds+timedelta.days*24*3600
            if age < maxAgeSecs:
                datedItems.append((age,item))
            else:
                tooOld=tooOld+1
        else:
            namedItems.append(item)
    log('%s: %d named items, %d dated items within age (max: %d), %d outdated items' % (fileName,len(namedItems),len(datedItems),maxCount,tooOld))
    if tooOld==0 and len(datedItems)<=maxCount:
        log('%s: no cleanup necessary, skipping update' % fileName)
        return

    datedItems=[item[1] for item in sorted(datedItems,reverse=True)[:maxCount]]

    # Generate output in temp file
    outFileName=fileName+'.cleaned'
    file=None
    try:
        log('%s: creating temporary file %s' % (fileName,outFileName))
        file=open(outFileName,'w')
        file.write('# settings\n')
        file.write('\n'.join(['']+datedItems+namedItems))
        file.write('\n\n# end of settings\n')
        log('%s: temporary file created OK' % fileName)
    except Exception as e:
        log('%s: cannot create temporary file %s: %s' % (fileName,outFileName,e))
        return        
    finally:
        if file:
            file.close()
    
    # Temp file OK, replace old file by temp
    try:
        os.remove(fileName)
        os.rename(outFileName,fileName)
        log('%s: replaced with cleaned version OK' % fileName)
    except Exception as e:
        log('%s: cannot replace with cleaned version: %s' % (fileName,outFileName,e))

logTypes={'single':'w','cumulative':'a','notfound':'a','default':'a'}
def cleanup():
    global log
    try:
        defaults={'max_age':'10','max_count':'10', 'log':'default'}
        config = ConfigParser.ConfigParser(defaults)
        config .add_section('logging')
        filesRead=config.read([iniFileName])
        logType=config.get('logging','log')
        logFile=open(logFileName,logTypes.get(logType,'a'))
        log('----- %s %s starting, log type: %s' % (datetime.now(),execName,logType))
        if len(filesRead)==0:
            raise Exception('Config file %s not found' % iniFileName)
        for file in sorted(glob.glob(settingsFilesPattern)):
            cleanSettings(file,config)
    except Exception as e:
        if log:
            log('Error: %s' % e)
    
    log('----- %s %s finished' % (datetime.now(),execName))
    
cleanup()