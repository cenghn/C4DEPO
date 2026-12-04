C4DEPO 1.0.7 · Cinema 4D 2027 / Windows

1.0.7 DEĞİŞİKLİKLERİ
- Tür sekmelerine Dokular, Gobolar ve Bokeh eklendi (önce yalnız Tümü'nde
  görünüyorlardı). Yedi sekme 1280 px pencerede de sığar.
- OpenPBR seçiliyken OpenPBR'ın birebir karşılamadığı malzemeler (anisotropi yönü,
  coat yönü, cam ek pürüzlülüğü, ışık yayma, dokulu ince film) artık hata vermez:
  Redshift Standard ile kurulur. Kart seçilince durum çubuğunda önceden sarı not,
  ekleyince nedeni yazılır. D:\Greyscalegorilla'da 2.676 malzemenin 218'i
  (anisotropi yönü: Embossed/Perforated Metal, paracord, kumaşlar) Standard'a geçer.
- Önizleme renderları ayrı klasöre kaydedilir: D:\C4DEklenti\Onizlemeler.
Katalog yeniden taranmaz (tarama kuralları değişmedi).
2.676 malzemenin model seçimi kütüphanede çevrimdışı denetlendi; sekmeler ve sarı not
C4D içinde görüldü.
C4D 2027.1'de test edildi (kod değişmedi):
- OpenPBR opaklık dokusu çalışıyor: Perforated Plastic'te delikler iki modelde de
  görünür, harita çıkarılınca kaybolur. Coffee Gauze Cotton Fabric dolu görünür,
  çünkü opaklık dokusu 244-255 aralığında (neredeyse tam opak); GSG'nin kendi
  önizlemesi de dolu.
- İnce filmli metal (Magnesium, 116.2 nm, IOR 1.45): Redshift Standard'da yalnız
  hafif sıcak ton, OpenPBR'da belirgin mor-pembe. Coat kapatılınca değişmez;
  birimler doğru (Standard nm, OpenPBR µm). Fark Redshift'in iki düğümünün metal
  üzerindeki ince film modelinden gelir, aktarım hatası değildir.
- Ctrl+Z (1.0.5'te doğrulanmamıştı): malzeme ekleme (Standard ve OpenPBR), yeni
  gobo ışığı, seçili ışığa gobo atama ve kameraya bokeh atama tek geri almayla
  tamamen geri döner (malzeme/ışık silinir, ışık dokusu ve kamera bokeh ayarları
  eski hâline gelir).
- OpenPBR -> Standard geçişi: OpenPBR seçiliyken Embossed Metals (anisotropi
  yönü haritalı) hatasız Redshift Standard ile kurulur, render doğru. Durum
  çubuğu notu ("Redshift Standard ile eklenecek: OpenPBR'da anisotropi yönü
  karşılığı yok") ve ekleme mesajındaki neden üretilir.

1.0.6 DEĞİŞİKLİKLERİ
Arayüz:
- Kaynaklar kutusu kaynak sayısına göre boyutlanır (1-5 satır, fazlası kutuda
  kayar); 3 kaynakta Figma ölçüsü.
- Tek kaynakta "Paketler" altındaki kaynak adı gösterilmez ve liste yukarı kayar:
  paket listesine 13 yerine 16 satır sığar. 0 veya 2+ kaynakta ad görünür.
- Üst çubukta "C4DEPO" yazar; sürüm yanında küçük ve silik (tam hali pencere
  başlığında).
Katalog yalnız tarama kuralları ya da kaynaklar değişince yeniden taranır;
sürüm yükseltmek tek başına yeniden tarama yaptırmaz.
Bu sürümün arayüz değişiklikleri C4D içinde görülmedi; ölçüler kodla hesaplandı.

1.0.5 DEĞİŞİKLİKLERİ
İlk açılışta katalog bir kez yeniden taranır; eski önizlemeler yeniden render ister.
Katalog (D:\Greyscalegorilla'da 10.312 kart -> 5.648):
- Ek haritalı malzemeler artık eklenir (önce 395 malzeme hata veriyordu): AO,
  puzzle matte, density, wrinkle ve coat normal kullanılmaz (not düşülür);
  edge tint -> Reflection/Specular Color; normal yoksa bump haritası Height Field
  bump olur. Aynı haritanın iki dosyası varsa ilki kullanılır.
- _NORM normal haritaları ve coatopacity tanınır (345 normal haritası artık
  malzemesine bağlanır); normalde _OGL, _DX'e tercih edilir.
- Animasyonlu gobo kareleri tek kartta toplanır (ör. "Abstract01 · 180 kare").
- HDRI'nın _sm küçük kopyası ayrı listelenmez; kart resmi olarak kullanılır.
- GSG ürün kodları adlardan temizlenir (GSG_MA032_A001_ gibi).
Işık ve kamera varlıkları artık malzemeye dönüşmez:
- Gobo -> Redshift Spot ışığının dokusu (Gobo ışığı ekle). Seçili bir RS Spot
  ışığı varsa ona atanır, yoksa yeni ışık oluşturulur. Animasyonlu gobolar
  döngüde oynar.
- Area Light Maps -> Redshift Area ışığının dokusu (Alan ışığı ekle); seçili RS
  Area ışığı varsa ona atanır.
- Bokeh -> görünümdeki etkin RS Camera'da Bokeh açılır, Diaphragm "Image" olur ve
  görüntü atanır (Kameraya bokeh ata). Etkin RS Camera yoksa açık hata verir.
- HDRI -> Dome Light (önceki gibi).
Arayüz: üst çubukta seçili tür sekmesinin adı kırpılmaz ("Tü…" hatası).
C4D 2027.1 içinde doğrulandı: Triplanar ayarları (Tri-Planar, Object), örnek
malzemelerin Standard/OpenPBR kurulumu ve renderı, gobo/animasyonlu gobo, alan
ışığı ve bokeh atamaları. Doğrulanmadı: Ctrl+Z ile geri alma, OpenPBR opaklık
dokusu. Bilinen fark: ince filmli metalde renk OpenPBR'da görünür, Redshift
Standard'da görünmez (değerler doğru aktarılır).

1.0.4 DEĞİŞİKLİKLERİ
Kaynaklar: GSG klasörleri kendiliğinden eklenmez; üst çubukta Sıfırla eklendi.
Malzeme: yalnız dokulu malzemelerde Subsurface rengi ve yarıçapı düzeltildi;
Transmission (cam), Emission ve Thin Film aktarımı eklendi.
Önizleme: Redshift'in kendi küre sahnesiyle 512 px render.
Arayüz Figma'nın iki sayfasıyla karşılaştırıldı: durum çubuğu her duruma göre
sol/sağ yazı ve renkli bildirim gösterir; yükleniyor, boş, önizleme yok/hata,
erişilemeyen kaynak ve boş paket yazıları Figma'daki gibidir; render alınmamış
malzemede düğme "Önizleme üret" olur. Ayrıntılar açılınca başlıklı panel olur
(Kaynak, Paket, Malzeme). "Kaynağı kaldır?" ve Sıfırla onayı özel çizilmiş
pencerededir. Konumu güncelle yalnız erişilemeyen kaynakta görünür.
Simge: arayüzün sarı rengiyle düz daire.
Ekleme seçenekleri (sağ panel, kaydedilir: Preferences\GSG_Library\settings.json):
- Redshift Standard / OpenPBR: malzemenin kurulacağı Redshift düğümü. OpenPBR
  eşlemesi Standard Surface -> OpenPBR kurallarını izler (sheen -> fuzz, ince film
  nm -> µm, subsurface yarıçap rengi -> Radius Scale). OpenPBR'ın birebir
  karşılamadığı özellikler için bkz. 1.0.6: bu malzemeler Standard ile kurulur.
- UV / Triplanar: Triplanar, tek bir RS UV Context Projection düğümünü Tri-Planar
  modunda Output'un UV Context girişine bağlar; tüm dokular, normal haritası ve
  displacement aynı projeksiyonu kullanır. Nesne uzayında çalışır. Etkin Triplanar
  düğmesine tıklamak bir tekrarın boyutunu (cm) değiştirir; varsayılan 100 cm.
- Önizleme seçili model ve projeksiyonla render edilir; her birleşim ayrı saklanır.
Tür filtresi: üst çubukta Tümü / Malzemeler / Modeller / HDRI sekmeleri paket
listesini türe göre süzer. Dokular, Gobolar ve Bokeh yalnız Tümü'nde görünür.

1.0.3 DÜZELTMELERİ
Kaydırma tutamağı başlangıç fare konumu ve başlangıç kaydırma değeriyle
hesaplanır; pencere konumuna ve tekrarlanan olaylara bağlı sürüklenme önlenir.
Tutamağın dışına tıklama sayfa kaydırır; Esc sürüklemeyi geri alır.
Kart yüksekliği, 12 px aralıklar, sağ önizleme alanı ve durum çubuğu
Figma ölçülerine yaklaştırıldı. Klasör ekle/konumu güncelle penceresi,
yerel düzenleme kutuları yerine tek özel çizim alanı kullanır.
Alanlar Unicode yazı, seçim, yön tuşları, Tab ve Ctrl+A/C/X/V destekler.
Klasör seçici ve pencere başlık çubuğu işletim sistemine aittir.
C4D dışında denetlendi; C4D içindeki gerçek giriş ve kaydırma doğrulaması
kullanıcı testinde yapılmalıdır. Birebir host görüntüsü doğrulanmadı.

1.0.2 DÜZELTMELERİ
Thin Walled giriş adı, kurulu Redshift StandardMaterial tanımından doğrulanan
refr_thin_walled olarak düzeltildi. Sheen ağırlığı, rengi ve pürüzlülüğü;
Coat ağırlığı, rengi, pürüzlülüğü, IOR, anisotropy ve rotation aktarımı eklendi.
Giriş adları Redshift/res/core/Data/Strings/en-US/rscore.json ile karşılaştırıldı.
Önizleme renderı başarısız olursa mevcut doku/hazır önizleme görünmeye devam eder.
Gönderilen beş malzemenin ayrıştırılması ve hedef parametrelerle düğüm kurma
mantığı C4D dışında denetlendi. Bu, gerçek Redshift render testi değildir.
Coat affect_color/affect_roughness gibi ilave seçenekler ve aşağıdaki diğer
karmaşık özellikler desteklenmediklerinde açık hata vermeye devam eder.

1.0.1 DÜZELTMELERİ
Kaydırılan görseller, simgeler ve yazılar görünür alan sınırında fiziksel
olarak kırpılır; durum çubuğuna taşmaz. Adsız dosyalarda dosya adı gösterilir.
Kaynak penceresinin etiketleri 16, düğmeleri 20 px olarak özel çizilir.
Thin Walled, Redshift Standard Material'ın ilgili bool girişine aktarılır.
Kağıt/kumaşta bu özelliğin tek başına açık olması artık aktarımı engellemez.
Diğer desteklenmeyen kanallar sessizce atlanmaz. 15 çevrimdışı kontrol geçti.
Gerçek C4D/Redshift çalıştırılmadı.

KURULUM
1. Cinema 4D'yi kapatın.
2. C4DEPO klasörünü TAMAMIYLA şu klasöre kopyalayın:
   C:\Program Files\Maxon Cinema 4D 2027\plugins\
3. Son dosya yolu plugins\C4DEPO\C4DEPO.pyp olmalıdır.
   Önceki GSG_Library eklenti klasörünü kaldırıp C4DEPO klasörünü koyun. İkinci bir eklenti
   kopyasını farklı adla aynı plugins klasörüne koymayın.
4. C4D'yi açın. Extensions > C4DEPO veya Shift+C > C4DEPO.

YENİ ARAYÜZ
Solda ayrı Kaynaklar ve Paketler bölümleri, ortada yan yana üç görselli
kart, sağda önizleme ve işlem düğmeleri bulunur. Sol ve sağ sütunlar eşittir.
Önce kaynağı, sonra o kaynağın paketini seçin; kartlara tek tıklamayla geçin.
Kaynak, paket, malzeme ve gerektiğinde ayrıntı alanı ayrı ayrı kayar.
Fare tekeri, kaydırma tutamağı ve kartlarda klavye okları kullanılabilir.
Uzun adların üzerine gelince tam ad görünür. Ayrıntılar kapalı başlar.

Yalnız kullanıcının eklediği klasörler kaynak olarak görünür. D:\GSG veya
D:\Greyscalegorilla gibi klasörler artık kendiliğinden eklenmez.
Sıfırla (üst çubuk, Yenile'nin solunda): onaydan sonra tüm kaynakları ve
taranmış katalogu temizler; eklenti boş kütüphaneyle açılır. Diskteki dosyalar
ve D:\C4DEklenti\Onizlemeler içindeki önizlemeler silinmez.
Klasör ekle: kaynağa ad verin, klasörünü seçin, Ekle'ye basın.
Konumu güncelle: kaynak erişilemez olunca Paketler alanında çıkar; taşınan
kaynağın yeni klasörünü seçin.
Ayrıntılar > Kaynağı katalogdan kaldır: yalnız katalog bağlantısını kaldırır.
Bu işlem diskteki kaynak dosyalarını silmez. Kaynaklar kopyalanmaz.
Yenile, kaynakları arka planda yeniden tarar. İlk açılışta tarama gerekebilir.
İşlemin/hatanın tamamını okumak için alt durum satırına tıklayın.

ÖNİZLEME VE EKLEME
Görsel sırası: kaydedilmiş özel sahne renderı, paketin hazır önizlemesi,
son olarak kaynak renk dokusu. Kaynak doku, malzeme renderı olarak sunulmaz.
Görseller yalnız görünür kartlar için yüklenir. Otomatik toplu render yoktur.
Önizlemeyi yenile, C4D düğüm önizlemesinin kullandığı Redshift küre sahnesini
kullanır (stüdyo HDRI ışığı, aynı kamera ve arka plan):
  <C4D kurulumu>\Redshift\res\materialpreview\sphere.c4d
Sahne yalnız okunur, hiç kaydedilmez. Önizleme 512 px render edilir
(C4D içinde Craft Soap 012 için yaklaşık 4 saniye). Eski önizlemeler bu
sürümde geçersiz sayılır; her malzeme için yeniden render gerekir.
Üretilen PNG önizlemeler D:\C4DEklenti\Onizlemeler içindedir (1.0.7'den önce
doğrudan D:\C4DEklenti içindeydi); görsel önbellek 200 MB'dır.
Redshift'in kendi doku önbelleği ayrıdır. Bellekteki görseller 512 px ile
sınırlanır ve en fazla 56 kayıt tutulur.

Malzemeyi ekle, Redshift malzemesini Malzeme Yöneticisi'ne ekler.
Seçili nesneye otomatik atama yapmaz. Model ve HDRI kayıtlarında düğme
Sahneye ekle olarak değişir. Yardımcı haritalar malzeme olarak eklenmez.

Yalnız doku haritası olan (USD'siz) malzemelerde: scatteringweight haritası
Subsurface ağırlığına, temel renk dokusu ayrı bir subsurface rengi yoksa
Subsurface rengine, scatteringdistancescale haritası Subsurface Radius
rengine bağlanır.

VERİLER VE UYUMLULUK
Mevcut kaynak ayarları C4D Preferences\GSG_Library içinden okunur.
sources.json: kaynak yolları ve görünen adlar. catalog.json: taranan kayıtlar.
Eklenti Program Files'a katalog, yazı görseli veya önizleme yazmaz.
Tür filtresi vardır; arama, favori ve son kullanılanlar eklenmedi.
Fontlar süreç içinde özel yüklenir; Windows'a font kurulmaz, pip gerekmez.
Inter Regular/SemiBold ve SIL Open Font License res\fonts altındadır.
Yüklenemezse Windows Segoe UI, yazı çizim hatasında C4D fontu kullanılır.
Kaynak ekleme, konum güncelleme, kaldırma ve sıfırlama pencereleri özel
çizilir; yalnız klasör seçici ve pencere başlık çubuğu işletim sistemine aittir.

Bu sürüm arayüz ve dönüştürücü güncellemesidir. Her USD/MaterialX ağı
desteklenmez. Sheen, temel Coat, Transmission (cam), Emission ve Thin Film
desteklenir: transmission -> Refraction (ağırlık, renk, ek pürüzlülük,
derinlik cm'ye çevrilerek, saçılma rengi ve yönü), emission -> Emission,
thin film -> Thin Film (nm). Dispersion, dokulu transmission_depth ve
bilinmeyen düğümler hata bildirir. Yalnız doku haritası olan malzemelerdeki
"thinfilm" haritaları kullanılmaz.
.tx görüntüleme ve aktarımı C4D/Redshift dosya desteğine bağlıdır.

DOĞRULAMA SINIRI
C4D açılmadı, eklenti C4D içine kurulmadı, gerçek Redshift renderı alınmadı.
Python sözdizimi, gezinme, pencere konumundan bağımsız tıklama koordinatları,
kaydırma, klavye, kaynak ayarları ve dosya çoğaltmama C4D dışında kontrol edildi.
Çevrimdışı arayüz görseli aynı çizim komutlarından üretilmiştir; bu görsel,
gerçek C4D içinde çalıştığının kanıtı değildir. C4D testi kullanıcıya bırakıldı.

Geliştirme eklenti kimliği 1000001 olarak korundu. Kimlik çakışması varsa
Python Console açıklama verir. Halka açık dağıtım için benzersiz Maxon ID gerekir.

Kaynaklar:
Maxon Python SDK: https://developers.maxon.net/docs/py/2027_0_0/modules/c4d.gui/GeUserArea/index.html
Inter 4.1: https://github.com/rsms/inter/releases/tag/v4.1
