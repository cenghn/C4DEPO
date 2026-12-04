# coding: utf-8
"""Three-column C4DEPO browser, using the Cinema 4D 2027 drawing API."""
from pathlib import Path
from collections import OrderedDict, deque
import math
import time
import traceback
import c4d
import json
from .catalog import Catalog, VERSION, atomic_json
from .converter import MODELS, normalize_options, effective_options
from .browser import (Rect, Layout, SourceFormLayout, SizeFormLayout, ConfirmLayout, Navigation, Scroll,
                      canonical, bitmap_slice, KIND_FILTERS)
from .text_ui import TextPainter, measure_text
from .fields import TextField
from . import assets

BG=(20,22,25)
PANEL=(28,31,34)
SURFACE=(35,39,43)
BORDER=(52,57,63)
TEXT=(242,243,244)
MUTED=(148,155,165)
FAINT=(104,110,119)
ACCENT=(246,184,76)
ERROR=(232,133,124)
SUCCESS=(126,201,148)
DISABLED=(14,16,18)
TONES={'muted':MUTED,'accent':ACCENT,'success':SUCCESS,'error':ERROR}


class ThumbnailCache:
    """Bounded memory; visible items only; bitmap operations on the UI thread."""
    def __init__(self,cache):
        self.cache=cache
        self.options=None
        self.bitmaps=OrderedDict()
        self.pending=deque()
        self.queued=set()
        self.failures={}

    def get(self,record):
        key=record['path']
        if key in self.bitmaps:
            self.bitmaps.move_to_end(key)
            return self.bitmaps[key]
        if key not in self.queued:
            self.pending.append(record)
            self.queued.add(key)
        return None

    def process(self):
        if not self.pending:
            return False
        record=self.pending.popleft()
        key=record['path']
        self.queued.discard(key)
        result=(None,'Önizleme bulunamadı')
        try:
            candidates=[(assets.cached_preview(record,self.cache,assets.PREVIEW_SCENE,self.options),'Redshift küre önizlemesi'),
                        (assets.ready_preview(record),'Paketle gelen hazır önizleme'),
                        (assets.source_preview(record),'Kaynak doku — malzeme renderı değil')]
            for filename,caption in candidates:
                if not filename:
                    continue
                bitmap=c4d.bitmaps.BaseBitmap()
                code=bitmap.InitWith(str(filename))
                if (code[0] if isinstance(code,tuple) else code)!=c4d.IMAGERESULT_OK:
                    continue
                w,h=bitmap.GetBw(),bitmap.GetBh()
                if max(w,h)>512:
                    ratio=512/max(w,h)
                    reduced=c4d.bitmaps.BaseBitmap()
                    if reduced.Init(max(1,round(w*ratio)),max(1,round(h*ratio)))!=c4d.IMAGERESULT_OK:
                        raise RuntimeError('Önizleme belleği ayrılamadı.')
                    bitmap.ScaleIt(reduced,256,True,True)
                    bitmap=reduced
                result=bitmap,caption
                break
        except Exception as error:
            self.failures[key]=str(error)
        self.bitmaps[key]=result
        self.bitmaps.move_to_end(key)
        while len(self.bitmaps)>56:
            self.bitmaps.popitem(last=False)
        return True

    def reset(self):
        self.bitmaps.clear()
        self.pending.clear()
        self.queued.clear()
        self.failures.clear()

    def invalidate(self,record):
        self.bitmaps.pop(record['path'],None)
        self.failures.pop(record['path'],None)


class SourceDialog(c4d.gui.GeDialog):
    """Styled text editing and native folder selection; sources are never copied."""
    def __init__(self,name='',path='',relink=False):
        super().__init__()
        self.name,self.path,self.relink=name,path,relink
        self.accepted=False
        self.area=None

    def CreateLayout(self):
        self.SetTitle('Kaynak konumunu güncelle' if self.relink else 'Klasör ekle')
        self.GroupBegin(10,c4d.BFH_SCALEFIT,cols=1)
        self.GroupBorderSpace(0,0,0,0)
        self.area=SourceFormArea(self)
        self.AddUserArea(100,c4d.BFH_SCALEFIT|c4d.BFV_SCALEFIT,initw=488,inith=SourceFormLayout(488,self.relink).height)
        self.AttachUserArea(self.area,100)
        self.GroupEnd()
        return True

    def InitValues(self):
        self.SetTimer(30)
        return True

    def DestroyWindow(self):
        self.SetTimer(0)

    def Timer(self,message):
        self.area.poll_drag()

    def Command(self,control,message):
        if control==18:
            self.Close()
        elif control==15:
            path=c4d.storage.LoadDialog(title='Kaynak klasörünü seçin',flags=c4d.FILESELECT_DIRECTORY)
            if path:
                self.area.fields['path']=TextField(path)
                if not self.area.fields['name'].text.strip():
                    self.area.fields['name']=TextField(Path(path).name)
                self.area.Redraw()
        elif control==19:
            path=self.area.fields['path'].text.strip().strip('"')
            if not path or not Path(path).is_dir():
                self.area.error='Klasöre erişilemiyor. Konumunu kontrol et.'
                self.area.Redraw()
                return True
            self.path=str(Path(path).resolve())
            self.name=self.area.fields['name'].text.strip() or Path(self.path).name
            self.accepted=True
            self.Close()
        return True


class LibraryArea(c4d.gui.GeUserArea):
    def __init__(self,dialog):
        super().__init__()
        self.dialog=dialog
        self.painter=TextPainter()
        self.geometry=None
        self.hits=[]
        self.scroll_info={}
        self.hover=None
        self.hover_at=0
        self.pointer=(0,0)
        self.last_draw_error=None
        self.icons={}
        self.dragging=None

    def GetMinSize(self):
        return 1280,720

    def Sized(self,w,h):
        self.geometry=None
        self.hover=None
        self.dragging=None

    def pen(self,color):
        self.DrawSetPen(c4d.Vector(*(v/255.0 for v in color)))

    def box(self,r,fill,border=None,radius=10):
        if r.w<=0 or r.h<=0:
            return
        visible=r.intersect(getattr(self,'_clip_rect',Rect(0,0,self.GetWidth(),self.GetHeight())))
        if visible.w<=0 or visible.h<=0:
            return
        if visible!=r:
            self.pen(fill)
            self.DrawRectangle(visible.x,visible.y,visible.right-1,visible.bottom-1)
            if border:
                self.pen(border)
                self.DrawFrame(visible.x,visible.y,visible.right-1,visible.bottom-1)
            return
        self.pen(fill)
        self.DrawRoundedRectangle(int(r.x),int(r.y),int(r.right-1),int(r.bottom-1),radius,radius)
        if border:
            self.pen(border)
            self.DrawRoundedFrame(int(r.x),int(r.y),int(r.right-1),int(r.bottom-1),radius,radius)

    def text(self,text,r,size=18,color=TEXT,background=PANEL,bold=False,center=False,wrap=False):
        self.painter.draw(self,text,round(r.x),round(r.y),round(r.w),round(r.h),size,color,background,bold,center,wrap)

    def hit(self,kind,value,rect,label='',enabled=True,clip=None):
        visible=rect.intersect(clip) if clip else rect
        if visible.w>0 and visible.h>0:
            self.hits.append((kind,value,visible,label,enabled))

    def button(self,label,rect,action,primary=False,enabled=True,clip=None):
        hover=self.hover and self.hover[:2]==('action',action)
        fill=ACCENT if primary and enabled else SURFACE if enabled else DISABLED
        color=BG if primary and enabled else TEXT if enabled else (91,96,105)
        self.box(rect,fill,MUTED if hover and enabled else BORDER,8)
        self.text(label,rect.inset(8),20,color,fill,primary,True)
        self.hit('action',action,rect,label,enabled,clip)

    def folder(self,x,y,dark=False,background=PANEL):
        name='folder-dark.svg' if dark else 'folder.svg'
        if name not in self.icons:
            bitmap=c4d.bitmaps.BaseBitmap()
            filename=Path(__file__).resolve().parent.parent/'res'/name
            result=bitmap.InitWithVectorFile(str(filename),24)
            code=result[0] if isinstance(result,tuple) else result
            self.icons[name]=bitmap if code==c4d.IMAGERESULT_OK else None
        bitmap=self.icons[name]
        if bitmap:
            self.pen(background)
            self.blit(bitmap,Rect(x,y,24,24),0,c4d.BMP_NORMALSCALED|c4d.BMP_ALLOWALPHA)

    def message(self,rect,title,description='',button=None):
        lines=description.split('\n') if description else []
        height=24+(3+18*len(lines) if lines else 0)
        center=rect.y+rect.h//2
        if button:
            br=Rect(rect.x+(rect.w-280)//2,center-24,280,48)
            top=br.y-12-height
            self.button(button[0],br,button[1],primary=button[1]=='add_source')
        else:
            top=center-height//2
        self.text(title,Rect(rect.x+12,top,rect.w-24,24),18,bold=True,center=True)
        for i,line in enumerate(lines):
            self.text(line,Rect(rect.x+12,top+27+i*18,rect.w-24,18),12,MUTED,center=True)

    def clipped(self,rect):
        self._clip_rect=rect.intersect(Rect(0,0,self.GetWidth(),self.GetHeight()))
        self.SetClippingRegion(int(rect.x),int(rect.y),int(rect.right-1),int(rect.bottom-1))

    def unclipped(self):
        self._clip_rect=Rect(0,0,self.GetWidth(),self.GetHeight())
        self.SetClippingRegion(0,0,self.GetWidth()-1,self.GetHeight()-1)

    def scroll_bar(self,name,viewport,content):
        scroll=self.dialog.scrolls[name]
        thumb=scroll.thumb(viewport,content)
        self.scroll_info[name]=viewport,content
        if thumb:
            track=Rect(viewport.right-6,viewport.y,6,viewport.h)
            self.box(track,BORDER,radius=3)
            self.box(thumb,MUTED,radius=3)
            self.hit('scroll',name,Rect(track.x-5,track.y,16,track.h),name)

    def nav_list(self,name,viewport,items,selected,height,kind):
        scroll=self.dialog.scrolls[name]
        scroll.clamp(len(items)*height,viewport.h)
        bar=len(items)*height>viewport.h
        self.clipped(viewport)
        first=max(0,int(scroll.offset//height))
        last=min(len(items),math.ceil((scroll.offset+viewport.h)/height))
        for i in range(first,last):
            value,label,unavailable=items[i]
            r=Rect(viewport.x,viewport.y+i*height-round(scroll.offset),viewport.w-(18 if bar else 0),height)
            active=value==selected
            hover=self.hover and self.hover[:2]==(kind,value)
            fill=ACCENT if active and kind=='package' else SURFACE if active or hover else PANEL
            color=ERROR if unavailable else BG if fill==ACCENT else TEXT
            if active or hover:
                self.box(r,fill,ACCENT if active and kind=='source' else None,8)
            self.folder(r.x+10,r.y+(height-24)//2,fill==ACCENT,fill)
            self.text(label,Rect(r.x+42,r.y+4,r.w-50,height-8),20,color,fill)
            self.hit(kind,value,r,label,clip=viewport)
        self.unclipped()
        self.scroll_bar(name,viewport,len(items)*height)

    def bitmap(self,bitmap,rect,radius=8):
        bw,bh=bitmap.GetBw(),bitmap.GetBh()
        ratio=min(rect.w/max(1,bw),rect.h/max(1,bh))
        w,h=max(1,round(bw*ratio)),max(1,round(bh*ratio))
        x,y=rect.x+(rect.w-w)//2,rect.y+(rect.h-h)//2
        self.blit(bitmap,Rect(x,y,w,h),radius,c4d.BMP_NORMALSCALED)

    def blit(self,bitmap,destination,radius,mode):
        crop=bitmap_slice(destination,self._clip_rect,bitmap.GetBw(),bitmap.GetBh())
        if not crop:
            return
        visible,source=crop
        args=(bitmap,visible.x,visible.y,visible.w,visible.h,
              source.x,source.y,source.w,source.h,mode)
        if radius and visible==destination:
            self.DrawBitmapRounded(*args,radius)
        else:
            self.DrawBitmap(*args)

    def draw_grid(self,g):
        d,nav=self.dialog,self.dialog.nav
        title=nav.package[1] if nav.package else 'Malzemeler'
        label=nav.source_label(nav.source) if nav.source else 'Kaynak ekleyerek başlayın'
        if d.catalog.running:
            title,label='Malzemeler',label+' · Taranıyor…'
        elif nav.source and not d.source_available():
            title,label='Malzemeler',label+' · Kaynak kullanılamıyor'
        elif nav.package:
            label+=' › '+title+' · '+str(len(nav.items))+' malzeme'
        titlew=min(round(measure_text(title,16)),g.middle.w//3)
        self.text(title,Rect(g.middle.x+12,g.middle.y+12,titlew,24),16)
        self.text(label,Rect(g.middle.x+24+titlew,g.middle.y+12,g.middle.w-titlew-36,24),16,MUTED)
        if d.catalog.running:
            self.clipped(g.grid)
            for i in range(6):
                r=g.card(i)
                self.box(r,SURFACE)
                image=Rect(r.x+12,r.y+12,r.w-24,r.w-24)
                self.box(image,BORDER,radius=6)
                self.box(Rect(r.x+12,image.bottom+12,max(40,r.w//2),14),BORDER,radius=4)
            self.text('Malzemeler hazırlanıyor…',Rect(g.grid.x,g.card(5).bottom+12,g.grid.w,24),16,MUTED)
            self.unclipped()
            return
        if not nav.sources:
            self.message(g.grid,'Kütüphanen henüz boş','Malzemelerini görmek için bir klasör ekle.',('Klasör ekle','add_source'))
            return
        if not d.source_available():
            self.message(g.grid,'Bu kaynağa ulaşılamıyor','Disk bağlı mı ve klasör yerinde mi kontrol et.')
            return
        if nav.hidden_by_filter():
            self.message(g.grid,'Bu kaynakta '+nav.kind+' yok','Tümü sekmesine dön veya başka bir kaynak seç.',('Tümünü göster','kind_all'))
            return
        if not nav.package:
            self.message(g.grid,'Bir paket seçin','Seçili kaynağın paketleri solda listelenir.')
            return
        if not nav.items:
            self.message(g.grid,'Bu paket henüz boş','Desteklenen bir malzeme bulunamadı. Kaynak klasörünü kontrol edip yeniden tarayın.',('Kaynak klasörünü aç','open_folder'))
            return
        scroll=d.scrolls['grid']
        scroll.clamp(g.grid_height(len(nav.items)),g.grid.h)
        self.clipped(g.grid)
        for i in g.visible_indices(len(nav.items),scroll.offset):
            record=nav.items[i]
            r=g.card(i,scroll.offset)
            selected=nav.record is record
            hover=self.hover and self.hover[:2]==('record',record['path'])
            self.box(r,SURFACE,ACCENT if selected else MUTED if hover else BORDER)
            image=Rect(r.x+13,r.y+13,r.w-26,r.w-26)
            cached=d.thumbnails.get(record)
            if cached and cached[0]:
                self.bitmap(cached[0],image,4)
            elif not cached:
                self.box(image,PANEL,radius=4)
                self.text('Hazırlanıyor…',Rect(image.x,image.y+image.h//2-12,image.w,24),12,MUTED,center=True)
            label=nav.labels[record['path']]
            self.text(label,Rect(r.x+13,image.bottom+12,r.w-26,26),18,background=SURFACE)
            self.hit('record',record['path'],r,label,clip=g.grid)
        self.unclipped()
        self.scroll_bar('grid',g.grid,g.grid_height(len(nav.items)))

    def draw_preview(self,g):
        d,nav=self.dialog,self.dialog.nav
        p=g.right.inset(13)
        title=nav.labels.get(nav.record['path'],nav.record['name']) if nav.record else 'Önizleme'
        title_height=64 if len(title)*13>p.w else 32
        self.text(title,Rect(p.x,p.y,p.w,title_height),24,bold=True,wrap=True)
        self.hit('title',None,Rect(p.x,p.y,p.w,title_height),title,False)
        size=min(162,round(p.w*.9)) if d.details_open else round(p.w*.9)
        # 244 = caption + three buttons; 104 = the two option rows (model, projection).
        preview_height=size if d.details_open else min(p.w,max(120,p.h-title_height-244-104))
        size=min(size,preview_height)
        preview=Rect(p.x,p.y+title_height+24,p.w,preview_height)
        image=Rect(p.x+(p.w-size)//2,preview.y+(preview.h-size)//2,size,size)
        cached=d.thumbnails.get(nav.record) if nav.record else None
        caption='Bir malzeme seçin' if nav.sources else 'Henüz malzeme seçilmedi'
        if d.catalog.running:
            self.message(preview,'Önizleme hazırlanıyor…','Görsel hazır olduğunda burada görünecek.')
            caption='Hazırlanıyor…'
        elif nav.source and not d.source_available():
            self.message(preview,'Önizleme kullanılamıyor','Kaynağa yeniden bağlandıktan\nsonra malzeme seç.')
            caption='Kaynak bağlantısı bekleniyor'
        elif nav.record and d.preview_error and not (cached and cached[0]):
            self.message(preview,'Önizleme oluşturulamadı',d.preview_error)
            caption='Önizleme işlemi tamamlanamadı'
        elif cached and cached[0]:
            self.bitmap(cached[0],image,10)
            caption=cached[1]
            if d.preview_error:
                kind='Kaynak doku' if caption.startswith('Kaynak doku') else 'Kayıtlı önizleme'
                caption=kind+' · Yenileme başarısız'
        elif nav.record:
            self.message(preview,'Önizleme bulunamadı','Bu malzemenin kayıtlı bir önizleme görseli yok.')
            caption='Henüz önizleme oluşturulmadı'
        elif nav.package and not nav.items:
            self.message(preview,'Önizleme yok','Malzemeler bulunduğunda burada görüntülenir.')
        else:
            self.message(preview,'Önizleme','Bir malzeme seçtiğinde burada görünecek.')
        y=preview.bottom+12
        self.text(caption,Rect(p.x,y,p.w,24),16,ERROR if d.preview_error else MUTED)
        self.hit('caption',None,Rect(p.x,y,p.w,24),caption,False)
        enabled=bool(nav.record and d.source_available() and not d.locked())
        label=assets.action_label(nav.record)
        y+=36
        is_material=bool(nav.record and nav.record['category']=='Malzemeler')
        self.draw_options(Rect(p.x,y,p.w,92),not d.locked() and (is_material or not nav.record))
        y+=104
        can_import=enabled and nav.record.get('kind')!='auxiliary' if nav.record else False
        self.button(label,Rect(p.x,y,p.w,52),'import',True,can_import)
        y+=64
        can_preview=enabled and nav.record['category']=='Malzemeler' if nav.record else False
        # No real render yet (nothing, or only the source texture): Figma says "Önizleme üret".
        rendered=bool(cached and cached[0] and not cached[1].startswith('Kaynak doku'))
        preview_label='Tekrar dene' if d.preview_error else 'Önizlemeyi yenile' if rendered else 'Önizleme üret'
        self.button(preview_label,Rect(p.x,y,p.w,52),'preview',enabled=can_preview)
        y+=64
        if not d.details_open:
            self.button('▸  Ayrıntılar',Rect(p.x,y,p.w,44),'details',enabled=not d.busy)
            return
        # Open state (Figma 06): the button becomes a panel titled "Ayrıntılar";
        # clicking the title closes it again.
        content=302
        detail=Rect(p.x,y,p.w,min(content,max(1,p.bottom-y)))
        self.box(detail,SURFACE,BORDER)
        self.clipped(detail.inset(1))
        scroll=d.scrolls['details']
        scroll.clamp(content,detail.h)
        y-=round(scroll.offset)
        x=p.x+12
        width=p.w-(18 if detail.h<content else 0)-24
        self.text('Ayrıntılar',Rect(x,y+12,width,28),20,background=SURFACE)
        self.hit('action','details',Rect(p.x,y,p.w,44),'Ayrıntıları kapat',not d.busy,detail)
        lines=['Kaynak: '+(nav.source_label(nav.source) if nav.source else 'Seçilmedi'),
               'Paket: '+(nav.package[1] if nav.package else 'Seçilmedi'),
               'Malzeme: '+(nav.labels.get(nav.record['path'],nav.record['name']) if nav.record else 'Seçilmedi')]
        for index,line in enumerate(lines):
            self.text(line,Rect(x,y+49+index*22,width,24),16,background=SURFACE)
            self.hit('detail',index,Rect(x,y+49+index*22,width,24),line,False,detail)
        self.text('Dosyalar mevcut konumlarından okunur.',Rect(x,y+127,width,20),14,MUTED,SURFACE)
        path=nav.record['path'] if nav.record else nav.source or ''
        self.text(path,Rect(x,y+158,width,20),12,MUTED,SURFACE)
        self.hit('path',None,Rect(x,y+158,width,20),path,False,detail)
        for index,(label,action) in enumerate([('Kaynak klasörünü aç','open_folder'),('Kaynağı katalogdan kaldır','remove_source')]):
            self.button(label,Rect(x,y+190+index*56,width,44),action,enabled=bool(nav.source) and not d.locked(),clip=detail)
        self.unclipped()
        self.scroll_bar('details',detail,content)

    def DrawMsg(self,x1,y1,x2,y2,message):
        try:
            self.OffScreenOn()
            self.unclipped()
            self.pen(BG)
            self.DrawRectangle(0,0,self.GetWidth()-1,self.GetHeight()-1)
            self.hits=[]
            self.scroll_info={}
            d,nav=self.dialog,self.dialog.nav
            g=Layout(self.GetWidth(),self.GetHeight(),len(nav.sources))
            self.geometry=g
            for r in [g.header,g.sources,g.packages,g.middle,g.right,g.status]:
                self.box(r,PANEL,BORDER)
            # The window title bar already shows "C4DEPO · version"; here the version is a quiet hint.
            name_width=round(measure_text('C4DEPO',20))+2
            version_width=round(measure_text(VERSION,14))+2
            self.text('C4DEPO',Rect(g.header.x+13,g.header.y+24,name_width,28),20,MUTED)
            self.text(VERSION,Rect(g.header.x+13+name_width+6,g.header.y+29,version_width,20),14,FAINT)
            title_width=name_width+6+version_width
            self.draw_kind_tabs(g.header.x+13+title_width+24,g.header.y+18,g.reset.x-12)
            self.button('Sıfırla',g.reset,'reset_sources',enabled=bool(nav.sources) and not d.locked())
            self.button('Yenile',g.refresh,'refresh',enabled=not d.locked())
            self.text('Kaynaklar',Rect(g.sources.x+12,g.sources.y+12,g.sources.w-24,32),24,bold=True)
            sources=[(s,nav.source_label(s)+(' · Erişilemiyor' if s in d.unavailable else ''),s in d.unavailable) for s in nav.sources]
            if sources:
                self.nav_list('sources',g.source_list,sources,nav.source,42,'source')
            else:
                self.text('Henüz kaynak eklenmedi.',g.source_list,16,MUTED)
            self.button('+  Klasör ekle',g.add_source,'add_source',enabled=not d.locked())
            self.text('Paketler',Rect(g.packages.x+12,g.packages.y+12,g.packages.w-24,32),24,bold=True)
            # With one source it is already shown selected above; repeat it only when there is a choice.
            if g.package_subtitle:
                self.text(nav.source_label(nav.source) if nav.source else 'Kaynak seçilmedi',Rect(g.packages.x+12,g.packages.y+49,g.packages.w-24,24),16,MUTED)
            if nav.source and not d.source_available():
                r=g.package_list
                top=max(r.y,r.y+r.h//2-92)
                self.text('Kaynağa erişilemiyor',Rect(r.x,top,r.w,24),18,bold=True,center=True)
                self.text(nav.source,Rect(r.x,top+27,r.w,18),12,MUTED,center=True)
                self.button('Konumu güncelle',Rect(r.x,top+57,r.w,48),'relink',enabled=not d.locked())
                self.button('Yeniden dene',Rect(r.x,top+117,r.w,48),'refresh',enabled=not d.locked())
            elif nav.packages:
                self.nav_list('packages',g.package_list,[(k,nav.package_label(k),False) for k in nav.packages],nav.package,38,'package')
            elif nav.hidden_by_filter():
                self.message(g.package_list,'Bu türde paket yok','Üst çubuktan başka bir tür seç.')
            else:
                self.message(g.package_list,'Henüz paket yok','Klasör eklediğinde paketlerin\nburada listelenir.')
            self.draw_grid(g)
            self.draw_preview(g)
            summary,status_line,tone=self.status_texts()
            self.box(Rect(g.status.x+12,g.status.y+20,8,8),ACCENT,radius=4)
            summary_width=min(g.status.w//2-44,round(measure_text(summary,16))+2)
            self.text(summary,Rect(g.status.x+32,g.status.y+12,summary_width,24),16,MUTED)
            status_width=min(g.status.right-13-(g.status.x+32+summary_width+24),round(measure_text(status_line,16))+2)
            self.text(status_line,Rect(g.status.right-13-status_width,g.status.y+12,status_width,24),16,TONES.get(tone,MUTED))
            self.hit('action','report',g.status,d.status)
            if not self.dragging and self.hover and time.monotonic()-self.hover_at>.65 and self.hover[3]:
                label=self.hover[3]
                width=min(self.GetWidth()-24,max(180,len(label)*8+24))
                x=min(max(12,self.pointer[0]+16),self.GetWidth()-width-12)
                y=min(self.pointer[1]+24,self.GetHeight()-44)
                tip=Rect(x,y,width,32)
                self.box(tip,SURFACE,MUTED,6)
                self.text(label,tip.inset(6),16,background=SURFACE)
            self.last_draw_error=None
        except Exception as error:
            if str(error)!=self.last_draw_error:
                print('[C4DEPO] Arayüz çizimi:\n'+traceback.format_exc())
            self.last_draw_error=str(error)
            self.unclipped()
            self.pen(BG)
            self.DrawRectangle(0,0,self.GetWidth()-1,self.GetHeight()-1)
            self.text('Arayüz çizilemedi. Python Console: '+str(error),Rect(24,24,self.GetWidth()-48,80),18,ERROR,BG)

    def segmented(self,rect,segments,enabled):
        """Two-state switch in the package-selection style: [(label, kind, value, active)]."""
        self.box(rect,SURFACE if enabled else DISABLED,BORDER,8)
        width=(rect.w-8)//len(segments)
        for index,(label,kind,value,active) in enumerate(segments):
            r=Rect(rect.x+4+index*width,rect.y+4,width if index<len(segments)-1 else rect.w-8-index*width,rect.h-8)
            hover=enabled and self.hover and self.hover[:2]==(kind,value)
            fill=ACCENT if active and enabled else BORDER if active or hover else SURFACE if enabled else DISABLED
            if active or hover:
                self.box(r,fill,None,6)
            color=BG if active and enabled else TEXT if enabled else (91,96,105)
            self.text(label,Rect(r.x+8,r.y+(r.h-24)//2,r.w-16,24),16,color,fill,active,True)
            self.hit(kind,value,r,label,enabled)

    def draw_options(self,rect,enabled):
        """Material model and projection used by 'Malzemeyi ekle' and the preview render."""
        o=self.dialog.options
        self.segmented(Rect(rect.x,rect.y,rect.w,40),
                       [(MODELS[m],'option',('model',m),o['model']==m) for m in ('standard','openpbr')],enabled)
        size='Triplanar · '+assets.format_size(o['triplanar_size'])
        self.segmented(Rect(rect.x,rect.y+52,rect.w,40),
                       [('UV','option',('triplanar',False),not o['triplanar']),
                        (size if o['triplanar'] else 'Triplanar','option',('triplanar',True),o['triplanar'])],enabled)

    def draw_kind_tabs(self,x,y,limit):
        """Header type filter: the active tab uses the package-selection style."""
        d,nav=self.dialog,self.dialog.nav
        for label,_ in KIND_FILTERS:
            # Measure bold: the active tab is drawn bold; tabs must not shift on selection.
            w=round(measure_text(label,18,True))+34
            if x+w>limit:
                break
            r=Rect(x,y,w,40)
            active=nav.kind==label
            hover=self.hover and self.hover[:2]==('filter',label)
            fill=ACCENT if active else SURFACE if hover else PANEL
            if active or hover:
                self.box(r,fill,None,8)
            color=BG if active else TEXT if hover else MUTED
            self.text(label,Rect(r.x+16,r.y+8,w-32,24),18,color,fill,active,True)
            self.hit('filter',label,r,label,not d.locked())
            x+=w+4

    def status_texts(self):
        """Left and right status texts per Figma state screens (01-08).
        A message from the last action (d.status other than 'Hazır') wins on the right."""
        d,nav=self.dialog,self.dialog.nav
        left=f'{len(d.catalog.records):,} malzeme · {len(nav.sources)} kaynak'.replace(',','.')
        right='Hazır'
        cached=d.thumbnails.bitmaps.get(nav.record['path']) if nav.record else None
        if d.catalog.running:
            left,right='Kaynak taranıyor…','Hazırlanıyor'
        elif not nav.sources:
            right='Kaynak ekleyin'
        elif nav.source and not d.source_available():
            left,right='Kaynağa erişilemiyor: '+nav.source,'Bağlantı bekleniyor'
        elif nav.package and not nav.items:
            right='Paket boş'
        elif nav.record and d.preview_error:
            left,right='Önizleme hatası · '+d.preview_error.splitlines()[0],'İşlem başarısız'
        elif nav.record and cached is not None and not cached[0]:
            left,right='Malzeme hazır · Önizleme henüz yok','Malzeme hazır'
        if nav.record and d.preview_error and not d.catalog.running:
            return left,right,'muted'
        message=d.status.splitlines()[0] if d.status else ''
        if message and message!='Hazır' and not d.catalog.running:
            # A later success message must not inherit an earlier error colour.
            return left,message,'error' if d.error else ('muted' if d.tone=='error' else d.tone)
        if d.catalog.running and d.tone!='muted':
            return left,message,d.tone
        return left,right,'muted'

    def target(self,x,y):
        return next((h for h in reversed(self.hits) if h[2].contains(x,y)),None)

    def mouse_position(self,msg):
        offset=self.Global2Local()
        if offset is None:
            return None
        return msg.GetInt32(c4d.BFM_INPUT_X)+offset['x'],msg.GetInt32(c4d.BFM_INPUT_Y)+offset['y']

    def update_hover(self,x,y):
        target=self.target(x,y)
        changed=(target[:2] if target else None)!=(self.hover[:2] if self.hover else None)
        self.pointer=(x,y)
        if changed:
            self.hover=target
            self.hover_at=time.monotonic()
            self.Redraw()

    def drag_scroll(self,name,msg):
        viewport,content=self.scroll_info[name]
        scroll=self.dialog.scrolls[name]
        pos=self.mouse_position(msg)
        if pos is None:
            return
        thumb=scroll.thumb(viewport,content)
        if thumb is None:
            return
        if not thumb.contains(viewport.right-3,pos[1]):
            scroll.move(viewport.h*.85*(1 if pos[1]>thumb.y else -1),content,viewport.h)
            self.Redraw()
            return
        self.dragging=(name,pos[1],scroll.offset)
        self.hover=None
        self.Redraw()

    def poll_scroll_drag(self):
        if not self.dragging:
            return False
        state=c4d.BaseContainer()
        if not self.GetInputState(c4d.BFM_INPUT_MOUSE,c4d.BFM_INPUT_MOUSELEFT,state):
            return True
        if not state.GetInt32(c4d.BFM_INPUT_VALUE):
            self.dragging=None
            self.hover=None
            self.Redraw()
            return True
        pos=self.mouse_position(state)
        name,anchor,original=self.dragging
        info=self.scroll_info.get(name)
        if pos and info:
            viewport,content=info
            self.dialog.scrolls[name].drag(pos[1]-anchor,viewport,content,original)
            self.Redraw()
        return True

    def InputEvent(self,msg):
        try:
            if self.dialog.busy:
                return False
            device=msg.GetInt32(c4d.BFM_INPUT_DEVICE)
            channel=msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            value=msg.GetInt32(c4d.BFM_INPUT_VALUE)
            if self.dragging:
                if device==c4d.BFM_INPUT_KEYBOARD and value and channel==c4d.KEY_ESC:
                    name,anchor,original=self.dragging
                    self.dialog.scrolls[name].offset=original
                    self.dragging=None
                    self.Redraw()
                return True
            if device==c4d.BFM_INPUT_KEYBOARD and value:
                delta={c4d.KEY_LEFT:-1,c4d.KEY_RIGHT:1,c4d.KEY_UP:-3,c4d.KEY_DOWN:3}.get(channel)
                if delta is not None and not self.dialog.catalog.running:
                    self.dialog.nav.move_selection(delta)
                    self.dialog.selection_changed()
                    self.ensure_visible()
                    self.Redraw()
                    return True
                return False
            if device!=c4d.BFM_INPUT_MOUSE:
                return False
            pos=self.mouse_position(msg)
            if pos is None:
                return False
            x,y=pos
            self.update_hover(x,y)
            if channel==c4d.BFM_INPUT_MOUSEMOVE:
                return True
            if channel==c4d.BFM_INPUT_MOUSEWHEEL:
                for name,(viewport,content) in self.scroll_info.items():
                    if viewport.contains(x,y):
                        steps=max(-6,min(6,value/120)) if abs(value)>=120 else (1 if value>0 else -1 if value<0 else 0)
                        self.dialog.scrolls[name].move(-steps*84,content,viewport.h)
                        self.Redraw()
                        return True
                return False
            if channel!=c4d.BFM_INPUT_MOUSELEFT or not value:
                return False
            hit=self.target(x,y)
            if not hit:
                return False
            kind,value,rect,label,enabled=hit
            if kind=='scroll':
                self.drag_scroll(value,msg)
            elif kind=='source' and not self.dialog.catalog.running:
                self.dialog.select_source(value)
            elif kind=='package' and not self.dialog.catalog.running:
                self.dialog.select_package(value)
            elif kind=='filter' and enabled:
                self.dialog.select_kind(value)
            elif kind=='option' and enabled:
                self.dialog.set_option(*value)
            elif kind=='record' and not self.dialog.catalog.running:
                self.dialog.nav.record=next(r for r in self.dialog.nav.items if r['path']==value)
                self.dialog.selection_changed()
            elif kind=='action' and enabled:
                self.dialog.perform(value)
            self.hover=None
            self.Redraw()
            return True
        except Exception as error:
            self.dialog.fail(error)
            return True

    def ensure_visible(self):
        nav=self.dialog.nav
        if not nav.record or not self.geometry:
            return
        index=next((i for i,r in enumerate(nav.items) if r is nav.record),0)
        g=self.geometry
        scroll=self.dialog.scrolls['grid']
        r=g.card(index,scroll.offset)
        if r.y<g.grid.y:
            scroll.offset-=g.grid.y-r.y
        elif r.bottom>g.grid.bottom:
            scroll.offset+=r.bottom-g.grid.bottom
        scroll.clamp(g.grid_height(len(nav.items)),g.grid.h)


class SourceFormArea(LibraryArea):
    """One canvas avoids native gadget borders/fonts changing the Figma form."""
    def __init__(self,dialog):
        super().__init__(dialog)
        self.fields={'name':TextField(dialog.name),'path':TextField(dialog.path)}
        self.focus='name'
        self.text_drag=None
        self.last_blink=0
        self.error=None

    def GetMinSize(self):
        return 488,SourceFormLayout(488,self.dialog.relink).height

    def draw_field(self,key,rect):
        field=self.fields[key]
        active=self.focus==key
        self.box(rect,BG,ACCENT if active else BORDER,8)
        inner=Rect(rect.x+14,rect.y+13,rect.w-28,26)
        cursor_x=measure_text(field.text[:field.cursor],18)
        field.scroll=max(0,min(field.scroll,cursor_x))
        if cursor_x-field.scroll>inner.w-3:
            field.scroll=cursor_x-inner.w+3
        full_width=max(inner.w,round(measure_text(field.text,18))+3)
        self.clipped(inner)
        text_x=inner.x-round(field.scroll)
        self.text(field.text,Rect(text_x,inner.y,full_width,26),18,background=BG)
        if active and field.selected():
            start,end=sorted((field.cursor,field.anchor))
            x0=round(measure_text(field.text[:start],18))
            x1=round(measure_text(field.text[:end],18))
            self.box(Rect(text_x+x0,inner.y,max(1,x1-x0),26),ACCENT,radius=0)
            self.text(field.selected(),Rect(text_x+x0,inner.y,max(1,x1-x0),26),18,BG,ACCENT)
        if active and int(time.monotonic()*2)%2==0:
            x=round(inner.x+cursor_x-field.scroll)
            self.pen(TEXT)
            self.DrawLine(x,inner.y+2,x,inner.bottom-2)
        self.unclipped()
        self.hit('field',key,rect,key)

    def DrawMsg(self,x1,y1,x2,y2,message):
        self.OffScreenOn()
        self.unclipped()
        self.hits=[]
        self.pen(PANEL)
        self.DrawRectangle(0,0,self.GetWidth()-1,self.GetHeight()-1)
        relink=self.dialog.relink
        g=SourceFormLayout(self.GetWidth(),relink)
        self.geometry=g
        self.text('Kaynak konumunu güncelle' if relink else 'Klasör ekle',g.title,26,bold=True)
        description='Klasörü taşıdıysan yeni konumunu seç.' if relink else 'Malzemelerin bulunduğu klasörü kütüphaneye ekle.'
        # A rejected folder is reported in place of the description (Figma notice text).
        self.text(self.error or description,g.description,18,ERROR if self.error else MUTED)
        self.text('Kaynak' if relink else 'Kaynak adı',g.name_label,16,MUTED)
        self.draw_field('name',g.name)
        self.text('Yeni konum' if relink else 'Klasör',g.path_label,16,MUTED)
        self.draw_field('path',g.path)
        self.button('Klasör seç…',g.choose,'choose')
        if g.note:
            self.text('Dosyalar bulundukları yerde kullanılır; kopyalanmaz.',g.note,18,MUTED)
        self.button('Vazgeç',g.cancel,'cancel')
        self.button('Kaydet' if relink else 'Ekle',g.accept,'accept',True)

    def cursor_at(self,key,x):
        field=self.fields[key]
        rect=getattr(self.geometry,key)
        offset=max(0,x-rect.x-14+field.scroll)
        low,high=0,len(field.text)
        while low<high:
            middle=(low+high)//2
            if measure_text(field.text[:middle+1],18)<offset:
                low=middle+1
            else:
                high=middle
        if low<len(field.text):
            a=measure_text(field.text[:low],18)
            b=measure_text(field.text[:low+1],18)
            if offset>(a+b)/2: low+=1
        return low

    def poll_drag(self):
        if self.text_drag:
            state=c4d.BaseContainer()
            if self.GetInputState(c4d.BFM_INPUT_MOUSE,c4d.BFM_INPUT_MOUSELEFT,state):
                if not state.GetInt32(c4d.BFM_INPUT_VALUE):
                    self.text_drag=None
                else:
                    position=self.mouse_position(state)
                    if position:
                        field=self.fields[self.text_drag]
                        field.move(self.cursor_at(self.text_drag,position[0]),True)
                        self.Redraw()
        blink=int(time.monotonic()*2)
        if blink!=self.last_blink:
            self.last_blink=blink
            self.Redraw()

    def InputEvent(self,msg):
        device=msg.GetInt32(c4d.BFM_INPUT_DEVICE)
        channel=msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
        value=msg.GetInt32(c4d.BFM_INPUT_VALUE)
        qualifiers=msg.GetInt32(c4d.BFM_INPUT_QUALIFIER)
        shift=bool(qualifiers&c4d.QUALIFIER_SHIFT)
        ctrl=bool(qualifiers&c4d.QUALIFIER_CTRL)
        if device==c4d.BFM_INPUT_MOUSE:
            position=self.mouse_position(msg)
            if not position: return False
            x,y=position
            self.update_hover(x,y)
            if channel==c4d.BFM_INPUT_MOUSEMOVE: return True
            if channel!=c4d.BFM_INPUT_MOUSELEFT or not value: return False
            hit=self.target(x,y)
            if not hit: return False
            if hit[0]=='field':
                self.focus=hit[1]
                field=self.fields[self.focus]
                field.move(self.cursor_at(self.focus,x),shift)
                if msg.GetInt32(c4d.BFM_INPUT_DOUBLECLICK): field.select_all()
                self.text_drag=self.focus
            elif hit[0]=='action':
                self.text_drag=None
                self.dialog.Command({'choose':15,'cancel':18,'accept':19}[hit[1]],c4d.BaseContainer())
            self.Redraw()
            return True
        if device!=c4d.BFM_INPUT_KEYBOARD or not value: return False
        field=self.fields[self.focus]
        typed=msg.GetString(c4d.BFM_INPUT_ASC)
        key=typed.lower() if typed else chr(channel).lower() if 32<=channel<127 else ''
        if ctrl and key in ('a','c','x','v'):
            if key=='a': field.select_all()
            elif key in ('c','x'):
                if field.selected(): c4d.CopyStringToClipboard(field.selected())
                if key=='x': field.insert('')
            elif key=='v': field.insert(c4d.GetStringFromClipboard() or '')
        elif channel==c4d.KEY_TAB:
            self.focus='path' if self.focus=='name' else 'name'
        elif channel==c4d.KEY_ENTER:
            self.dialog.Command(19,c4d.BaseContainer())
        elif channel==c4d.KEY_ESC:
            self.dialog.Command(18,c4d.BaseContainer())
        elif channel==c4d.KEY_BACKSPACE: field.backspace()
        elif channel==c4d.KEY_DELETE: field.delete()
        elif channel==c4d.KEY_HOME: field.move(0,shift)
        elif channel==c4d.KEY_END: field.move(len(field.text),shift)
        elif channel in (c4d.KEY_LEFT,c4d.KEY_RIGHT):
            if not shift and field.selected():
                field.move(min(field.cursor,field.anchor) if channel==c4d.KEY_LEFT else max(field.cursor,field.anchor))
            else: field.move(field.cursor+(-1 if channel==c4d.KEY_LEFT else 1),shift)
        elif typed and not ctrl: field.insert(typed)
        else: return False
        self.Redraw()
        return True


class SizeFormArea(SourceFormArea):
    """One numeric field, drawn and edited like the source form."""
    def __init__(self,dialog):
        super().__init__(dialog)
        self.fields={'name':TextField(dialog.text),'path':TextField('')}
        self.focus='name'

    def GetMinSize(self):
        return 488,SizeFormLayout(488).height

    def DrawMsg(self,x1,y1,x2,y2,message):
        self.OffScreenOn()
        self.unclipped()
        self.hits=[]
        self.pen(PANEL)
        self.DrawRectangle(0,0,self.GetWidth()-1,self.GetHeight()-1)
        g=SizeFormLayout(self.GetWidth())
        self.geometry=g
        self.text('Triplanar ölçeği',g.title,26,bold=True)
        self.text(self.error or 'Dokunun bir tekrarının gerçek boyutu.',g.description,18,ERROR if self.error else MUTED)
        self.text('Boyut (cm)',g.name_label,16,MUTED)
        self.draw_field('name',g.name)
        self.button('Vazgeç',g.cancel,'cancel')
        self.button('Kaydet',g.accept,'accept',True)

    def InputEvent(self,msg):
        # Single field: Tab has nowhere to go.
        if msg.GetInt32(c4d.BFM_INPUT_DEVICE)==c4d.BFM_INPUT_KEYBOARD and msg.GetInt32(c4d.BFM_INPUT_CHANNEL)==c4d.KEY_TAB:
            return True
        return super().InputEvent(msg)


class SizeDialog(c4d.gui.GeDialog):
    def __init__(self,size):
        super().__init__()
        self.text=('%g' % round(float(size),2))
        self.size=float(size)
        # SourceFormArea reads these; the size form only uses its first field.
        self.name,self.path,self.relink=self.text,'',False
        self.accepted=False
        self.area=None

    def CreateLayout(self):
        self.SetTitle('Triplanar ölçeği')
        self.GroupBegin(10,c4d.BFH_SCALEFIT,cols=1)
        self.GroupBorderSpace(0,0,0,0)
        self.area=SizeFormArea(self)
        self.AddUserArea(100,c4d.BFH_SCALEFIT|c4d.BFV_SCALEFIT,initw=488,inith=SizeFormLayout(488).height)
        self.AttachUserArea(self.area,100)
        self.GroupEnd()
        return True

    def InitValues(self):
        self.SetTimer(30)
        return True

    def DestroyWindow(self):
        self.SetTimer(0)

    def Timer(self,message):
        self.area.poll_drag()

    def Command(self,control,message):
        if control==18:
            self.Close()
        elif control==19:
            text=self.area.fields['name'].text.strip().replace(',','.')
            try:
                size=float(text)
            except ValueError:
                size=0
            if not 0.01<=size<=100000:
                self.area.error='0.01 ile 100000 cm arasında bir sayı girin.'
                self.area.Redraw()
                return True
            self.size=size
            self.accepted=True
            self.Close()
        return True


class ConfirmArea(LibraryArea):
    """Figma 'Kaynağı kaldır?' window drawn on one canvas, like the source form."""
    def GetMinSize(self):
        return 488,ConfirmLayout(488).height

    def DrawMsg(self,x1,y1,x2,y2,message):
        self.OffScreenOn()
        self.unclipped()
        self.hits=[]
        self.pen(PANEL)
        self.DrawRectangle(0,0,self.GetWidth()-1,self.GetHeight()-1)
        d=self.dialog
        g=ConfirmLayout(self.GetWidth())
        self.text(d.title,g.title,26,bold=True)
        self.text(d.description,g.description,18,MUTED,wrap=True)
        self.box(g.card,SURFACE,None,8)
        self.text(d.item[0],g.name,20,bold=True,background=SURFACE)
        self.text(d.item[1],g.detail,16,MUTED,SURFACE)
        self.hit('detail',None,g.detail,d.item[1],False)
        self.button('Vazgeç',g.cancel,'cancel')
        self.button(d.accept_label,g.accept,'accept',True)

    def InputEvent(self,msg):
        device=msg.GetInt32(c4d.BFM_INPUT_DEVICE)
        channel=msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
        value=msg.GetInt32(c4d.BFM_INPUT_VALUE)
        if device==c4d.BFM_INPUT_MOUSE:
            position=self.mouse_position(msg)
            if not position: return False
            self.update_hover(*position)
            if channel!=c4d.BFM_INPUT_MOUSELEFT or not value: return channel==c4d.BFM_INPUT_MOUSEMOVE
            hit=self.target(*position)
            if hit and hit[0]=='action':
                self.dialog.finish(hit[1]=='accept')
            return True
        if device==c4d.BFM_INPUT_KEYBOARD and value:
            if channel==c4d.KEY_ENTER: self.dialog.finish(True); return True
            if channel==c4d.KEY_ESC: self.dialog.finish(False); return True
        return False


class ConfirmDialog(c4d.gui.GeDialog):
    def __init__(self,title,description,item,accept_label):
        super().__init__()
        self.title,self.description,self.item,self.accept_label=title,description,item,accept_label
        self.accepted=False
        self.area=None

    def CreateLayout(self):
        self.SetTitle(self.title)
        self.GroupBegin(10,c4d.BFH_SCALEFIT,cols=1)
        self.GroupBorderSpace(0,0,0,0)
        self.area=ConfirmArea(self)
        self.AddUserArea(100,c4d.BFH_SCALEFIT|c4d.BFV_SCALEFIT,initw=488,inith=ConfirmLayout(488).height)
        self.AttachUserArea(self.area,100)
        self.GroupEnd()
        return True

    def finish(self,accepted):
        self.accepted=accepted
        self.Close()


def confirm(title,description,item,accept_label):
    dialog=ConfirmDialog(title,description,item,accept_label)
    dialog.Open(c4d.DLG_TYPE_MODAL,defaultw=488,defaulth=ConfirmLayout(488).height)
    return dialog.accepted


class LibraryDialog(c4d.gui.GeDialog):
    def __init__(self):
        super().__init__()
        self.storage=Path(c4d.storage.GeGetC4DPath(c4d.C4D_PATH_PREFS))/'GSG_Library'
        # Own subfolder: previews are not mixed with the user's files in D:\C4DEklenti.
        self.preview_cache=Path(r'D:\C4DEklenti\Onizlemeler')
        self.catalog=Catalog(self.storage)
        self.nav=Navigation()
        self.scrolls={name:Scroll() for name in ['sources','packages','grid','details']}
        self.thumbnails=ThumbnailCache(self.preview_cache)
        self.options=self.load_options()
        self.thumbnails.options=self.options
        self.area=LibraryArea(self)
        self.busy=False
        self.details_open=False
        self.status='Hazır'
        self.tone='muted'
        self.error=False
        self.preview_error=''
        self.unavailable=set()
        self.last_source_check=0
        self.operation=None

    def CreateLayout(self):
        self.SetTitle('C4DEPO · '+VERSION)
        self.GroupBegin(10,c4d.BFH_SCALEFIT|c4d.BFV_SCALEFIT,cols=1)
        self.GroupBorderSpace(0,0,0,0)
        self.AddUserArea(100,c4d.BFH_SCALEFIT|c4d.BFV_SCALEFIT,initw=1280,inith=800)
        self.AttachUserArea(self.area,100)
        self.GroupEnd()
        return True

    def InitValues(self):
        self.rebuild()
        self.SetTimer(30)
        if self.catalog.sources and not self.catalog.records:
            self.start_scan()
        return True

    def DestroyWindow(self):
        self.SetTimer(0)
        # A queued scene operation must never run later when this window reopens.
        self.operation=None
        self.busy=False
        self.area.dragging=None
        self.thumbnails.reset()

    def locked(self):
        return self.busy or self.catalog.running

    def source_available(self):
        return bool(self.nav.source and self.nav.source not in self.unavailable)

    def check_sources(self):
        previous=self.unavailable
        self.unavailable={p for p in self.catalog.sources if not Path(p).is_dir()}
        self.last_source_check=time.monotonic()
        return previous!=self.unavailable

    def rebuild(self):
        self.nav.rebuild(self.catalog.sources,self.catalog.records,self.catalog.source_names)
        self.check_sources()
        for scroll in self.scrolls.values():
            scroll.offset=0
        self.thumbnails.reset()
        self.selection_changed()

    def selection_changed(self):
        self.preview_error=''
        self.error=False
        self.status='Hazır'
        self.tone='muted'
        if self.nav.record:
            self.thumbnails.get(self.nav.record)
            self.model_notice()
        self.area.Redraw()

    def model_notice(self):
        """Tell before adding when OpenPBR is selected but this material will use Standard."""
        record=self.nav.record
        if self.options['model']!='openpbr' or record['category']!='Malzemeler' or record.get('kind')=='auxiliary':
            return
        try:
            _,reasons=effective_options(assets.material_data(record),self.options)
        except Exception:
            return  # unreadable sources report their own error on add
        if reasons:
            self.status='Redshift Standard ile eklenecek: OpenPBR\'da '+', '.join(reasons)+' karşılığı yok'
            self.tone='accent'

    def select_source(self,source):
        self.nav.select_source(source)
        self.scrolls['packages'].offset=self.scrolls['grid'].offset=0
        self.details_open=False
        self.selection_changed()

    def select_package(self,key):
        self.nav.select_package(key)
        self.scrolls['grid'].offset=0
        self.selection_changed()

    def load_options(self):
        try:
            saved=json.loads((self.storage/'settings.json').read_text(encoding='utf8'))
            return normalize_options(saved if isinstance(saved,dict) else {})
        except (OSError,ValueError,TypeError):
            return normalize_options({})

    def set_option(self,key,value):
        """Model/projection switch. Clicking the active Triplanar segment edits its size."""
        if key=='triplanar' and value and self.options['triplanar']:
            form=SizeDialog(self.options['triplanar_size'])
            form.Open(c4d.DLG_TYPE_MODAL,defaultw=488,defaulth=SizeFormLayout(488).height)
            if not form.accepted:
                return
            key,value='triplanar_size',form.size
        elif self.options.get(key)==value:
            return
        self.options=normalize_options(dict(self.options,**{key:value}))
        self.thumbnails.options=self.options
        try:
            atomic_json(self.storage/'settings.json',self.options)
        except OSError as error:
            self.fail(error)
            return
        # Previews are stored per model/projection: reload what exists for the new choice.
        self.thumbnails.reset()
        self.selection_changed()

    def select_kind(self,kind):
        if kind==self.nav.kind:
            return
        self.nav.select_kind(kind)
        self.scrolls['packages'].offset=self.scrolls['grid'].offset=0
        self.selection_changed()

    def start_scan(self,notice=None,tone='muted'):
        if self.locked():
            return
        self.catalog.save_sources()
        self.catalog.start()
        self.notify(notice or 'Kaynaklar taranıyor…',tone if notice else 'muted')

    def notify(self,text,tone='muted'):
        """Status-bar notice with the Figma colours: accent, success, error or muted."""
        self.status=text
        self.tone=tone
        self.error=tone=='error'
        self.area.Redraw()

    def fail(self,error):
        self.tone='error'
        self.error=True
        self.status='İşlem tamamlanmadı: '+str(error)
        print('[C4DEPO]\n'+traceback.format_exc())
        self.area.Redraw()

    def Timer(self,message):
        try:
            if self.operation:
                action,self.operation=self.operation,None
                self.execute(action)
                return
            if self.catalog.poll():
                errors=list(self.catalog.errors)
                self.rebuild()
                self.notify('\n'.join(errors) if errors else 'Tarama tamamlandı','error' if errors else 'muted')
            if not self.busy and not self.catalog.running:
                if self.area.poll_scroll_drag():
                    return
                if self.thumbnails.process():
                    self.area.Redraw()
                if time.monotonic()-self.last_source_check>3 and self.check_sources():
                    self.area.Redraw()
                state=c4d.BaseContainer()
                if self.area.GetInputState(c4d.BFM_INPUT_MOUSE,c4d.BFM_INPUT_MOUSELEFT,state):
                    pos=self.area.mouse_position(state)
                    if pos:
                        self.area.update_hover(*pos)
                if self.area.hover and .65<time.monotonic()-self.area.hover_at<.85:
                    self.area.Redraw()
        except Exception as error:
            self.fail(error)

    def perform(self,action):
        if action=='report':
            c4d.gui.MessageDialog(self.status)
            return
        if action=='details' and not self.busy:
            self.details_open=not self.details_open
            self.area.Redraw()
            return
        if self.locked():
            return
        try:
            if action in ('import','preview'):
                if not self.nav.record or not self.source_available() or self.nav.record.get('kind')=='auxiliary':
                    return
                if action=='preview' and self.nav.record['category']!='Malzemeler':
                    return
                self.busy=True
                self.operation=action
                self.status='Önizleme hazırlanıyor…' if action=='preview' else assets.action_label(self.nav.record)+'…'
                self.area.Redraw()
            elif action=='refresh':
                self.start_scan()
            elif action=='kind_all':
                self.select_kind('Tümü')
            elif action in ('add_source','relink'):
                old=self.nav.source if action=='relink' else None
                if action=='relink' and not old:
                    return
                form=SourceDialog(self.nav.source_label(old) if old else '',old or '',bool(old))
                form.Open(c4d.DLG_TYPE_MODAL,defaultw=488,defaulth=SourceFormLayout(488,bool(old)).height)
                if not form.accepted:
                    return
                if any(canonical(p)==canonical(form.path) for p in self.catalog.sources if p!=old):
                    self.notify('Bu klasör zaten kaynaklar arasında.')
                    return
                if old:
                    self.catalog.sources=[form.path if p==old else p for p in self.catalog.sources]
                    self.catalog.source_names.pop(old,None)
                else:
                    self.catalog.sources.append(form.path)
                self.nav.source=form.path
                self.nav.package=self.nav.record=None
                self.catalog.source_names[form.path]=form.name
                self.start_scan('Konum güncellendi. Malzemeler taranıyor…' if old else
                                'Kaynak eklendi. Malzemeler taranıyor…','accent')
            elif action=='remove_source' and self.nav.source:
                source=self.nav.source
                name=self.nav.source_label(source)
                if confirm('Kaynağı kaldır?',name+' kaynağı kütüphaneden çıkarılacak. Diskteki dosyalar silinmez.',
                           (name,source),'Kaynağı kaldır'):
                    self.catalog.sources=[p for p in self.catalog.sources if p!=source]
                    self.catalog.source_names.pop(source,None)
                    self.catalog.records=[r for r in self.catalog.records if r['source']!=source]
                    self.catalog.save_sources()
                    self.rebuild()
                    self.start_scan('Kaynak kütüphaneden kaldırıldı.','success')
            elif action=='reset_sources' and self.catalog.sources:
                count=len(self.catalog.sources)
                if confirm('Kaynakları sıfırla?','Tüm kaynaklar kütüphaneden çıkarılacak. Diskteki dosyalar ve '
                           'kaydedilmiş önizlemeler silinmez.',(f'{count} kaynak','Katalog boş kütüphaneyle başlar'),'Sıfırla'):
                    self.catalog.reset()
                    self.details_open=False
                    self.rebuild()
                    self.notify('Kaynaklar sıfırlandı.','success')
            elif action=='open_folder':
                folder=Path(self.nav.record['path']).parent if self.nav.record else Path(self.nav.source) if self.nav.source else None
                if not folder or not folder.is_dir():
                    raise ValueError('Kaynak klasörüne erişilemiyor.')
                c4d.storage.ShowInFinder(str(folder),False)
        except Exception as error:
            self.fail(error)

    def execute(self,action):
        try:
            c4d.StatusSetSpin()
            if action=='preview':
                assets.render_preview(self.nav.record,self.preview_cache,assets.PREVIEW_SCENE,self.options)
                self.thumbnails.invalidate(self.nav.record)
                self.thumbnails.get(self.nav.record)
                self.preview_error=''
                self.status='Önizleme kaydedildi · D:\\C4DEklenti\\Onizlemeler'
            else:
                self.status=assets.add_to_document(self.nav.record,self.options)
            self.error=False
        except Exception as error:
            if action=='preview':
                # Short reason in the panel (Figma 04); full text stays in the status report.
                self.preview_error=(str(error).strip().splitlines() or ['İşlem tamamlanamadı.'])[0]
            self.fail(error)
        finally:
            self.busy=False
            c4d.StatusClear()
            self.area.Redraw()
