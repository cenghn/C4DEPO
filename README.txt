C4DEPO 1.0.7 · Cinema 4D 2027 / Windows

1.0.7 CHANGES

Added Textures, Gobos, and Bokeh to the type tabs (previously only visible under All). All seven tabs fit even within a 1280 px window.

When OpenPBR is selected, materials with features not directly supported by OpenPBR (anisotropy rotation, coat rotation, glass extra roughness, emission, textured thin film) no longer throw an error; they are built using Redshift Standard instead. Selecting a card displays a yellow notice in the status bar beforehand, and the reason is shown upon adding. In D:\Greyscalegorilla, 218 out of 2,676 materials (anisotropy rotation: Embossed/Perforated Metal, paracord, fabrics) fall back to Standard.

Preview renders are saved to a separate folder: D:\C4DEklenti\Onizlemeler.
The catalog is not rescanned (scanning rules did not change).
Model selection for 2,676 materials was audited offline in the library; the tabs and yellow notice were verified inside C4D.
Tested in C4D 2027.1 (no code changes):

OpenPBR opacity texture works: holes in Perforated Plastic are visible in both models and disappear when the map is removed. Coffee Gauze Cotton Fabric renders solid because its opacity texture is in the 244–255 range (nearly fully opaque); GSG's own preview is also solid.

Thin-film metal (Magnesium, 116.2 nm, IOR 1.45): only a slight warm tint in Redshift Standard, distinct magenta-pink in OpenPBR. Disabling Coat makes no difference; units are accurate (Standard in nm, OpenPBR in µm). The difference stems from Redshift's two nodes' thin-film models on metals, not a translation error.

Ctrl+Z (unverified in 1.0.5): adding a material (Standard and OpenPBR), adding a new gobo light, assigning a gobo to a selected light, and assigning bokeh to a camera all revert completely in a single undo step (the material/light is deleted, and light texture and camera bokeh settings are restored).

OpenPBR -> Standard fallback: with OpenPBR selected, Embossed Metals (with anisotropy rotation maps) builds cleanly with Redshift Standard and renders properly. Both the status bar notice ("Will be added with Redshift Standard: no anisotropy rotation equivalent in OpenPBR") and the reason in the add message are generated.

1.0.6 CHANGES
UI:

The Sources box scales dynamically with the number of sources (1–5 rows, scrolls inside the box beyond that); matches Figma dimensions at 3 sources.

With a single source, the source name under "Packages" is hidden and the list shifts up, fitting 16 rows instead of 13 in the package list. The name is shown with 0 or 2+ sources.

The top bar displays "C4DEPO" with the version number small and muted next to it (full title appears in the window title bar).
The catalog is rescanned only when scanning rules or sources change; upgrading the version alone does not trigger a rescan.
UI changes in this version were not viewed inside C4D; dimensions were calculated via code.

1.0.5 CHANGES
On first launch, the catalog is rescanned once; old previews require re-rendering.
Catalog (reduced from 10,312 cards to 5,648 in D:\Greyscalegorilla):

Materials with additional maps are now added (previously 395 materials failed): AO, puzzle matte, density, wrinkle, and coat normal are skipped (a note is logged); edge tint -> Reflection/Specular Color; if no normal map is present, the bump map becomes a Height Field bump. If two files exist for the same map, the first one is used.

_NORM normal maps and coatopacity are recognized (345 normal maps are now linked to their materials); _OGL is preferred over _DX for normal maps.

Animated gobo frames are grouped into a single card (e.g., "Abstract01 · 180 frames").

The _sm thumbnail copy of an HDRI is no longer listed separately; it is used as the card thumbnail.

GSG product codes are stripped from names (such as GSG_MA032_A001_).
Light and camera assets are no longer converted into materials:

Gobo -> texture of a Redshift Spot light (Add gobo light). If a RS Spot light is selected, it is assigned to it; otherwise, a new light is created. Animated gobos play in a loop.

Area Light Maps -> texture of a Redshift Area light (Add area light); if a RS Area light is selected, it is assigned to it.

Bokeh -> enables Bokeh on the active RS Camera in the viewport, sets Diaphragm to "Image", and assigns the image (Assign bokeh to camera). Displays a clear error if there is no active RS Camera.

HDRI -> Dome Light (same as before).
UI: the selected type tab's label is no longer truncated in the top bar (fixes the "Tü…" bug).
Verified inside C4D 2027.1: Triplanar settings (Tri-Planar, Object), Standard/OpenPBR setup and rendering of sample materials, gobo/animated gobo, area light, and bokeh assignments. Unverified: Ctrl+Z undo, OpenPBR opacity texture. Known difference: on thin-film metals, color is visible in OpenPBR but not in Redshift Standard (values are transferred accurately).

1.0.4 CHANGES
Sources: GSG folders are no longer added automatically; Reset was added to the top bar.
Material: fixed Subsurface color and radius on texture-only materials; added Transmission (glass), Emission, and Thin Film translation.
Preview: 512 px render using Redshift's native sphere scene.
The UI was compared against both Figma pages: the status bar displays context-sensitive left/right text and colored notifications; loading, empty, no preview/error, unreachable source, and empty package messages match Figma; for unrendered materials, the button changes to "Generate preview". Expanding Details opens a titled panel (Source, Package, Material). "Remove source?" and Reset confirmations use custom-drawn dialogs. Update location appears only on unreachable sources.
Icon: flat circle in the UI's yellow accent color.
Add options (right panel, saved to: Preferences\GSG_Library\settings.json):

Redshift Standard / OpenPBR: the Redshift shader node used to build the material. OpenPBR mapping follows Standard Surface -> OpenPBR rules (sheen -> fuzz, thin film nm -> µm, subsurface radius color -> Radius Scale). For features not directly supported by OpenPBR, see 1.0.6: these materials are built with Standard.

UV / Triplanar: Triplanar connects a single RS UV Context Projection node in Tri-Planar mode to the Output's UV Context input; all textures, normal map, and displacement share the same projection. Operates in Object space. Clicking the active Triplanar button changes the repeat size (cm); default is 100 cm.

Previews are rendered using the selected model and projection; each combination is stored separately.
Type filter: All / Materials / Models / HDRI tabs in the top bar filter the package list by type. Textures, Gobos, and Bokeh appear only under All.

1.0.3 FIXES
The scrollbar thumb is calculated using the initial mouse position and initial scroll offset, preventing drift caused by window position or repeated events. Clicking outside the thumb scrolls by page; Esc cancels dragging.
Card height, 12 px spacing, the right preview pane, and the status bar were aligned closer to Figma dimensions. The Add Folder / Update Location dialog uses a single custom-drawn input field instead of native edit boxes.
Fields support Unicode text, selection, arrow keys, Tab, and Ctrl+A/C/X/V.
The folder picker and window title bar belong to the operating system.
Audited outside C4D; actual input and scrolling inside C4D must be verified through user testing. Exact host rendering was not verified.

1.0.2 FIXES
The Thin Walled input name was fixed to refr_thin_walled, verified against the installed Redshift StandardMaterial definition. Added translation for Sheen weight, color, and roughness; and Coat weight, color, roughness, IOR, anisotropy, and rotation.
Input names were cross-checked against Redshift/res/core/Data/Strings/en-US/rscore.json.
If preview rendering fails, the existing texture or bundled preview remains visible.
Parsing of the five submitted materials and node-building logic with target parameters were audited outside C4D. This is not an actual Redshift render test.
Additional options like Coat affect_color/affect_roughness and the other complex features listed below continue to raise explicit errors when unsupported.

1.0.1 FIXES
Scrolled images, icons, and text are physically clipped at the visible viewport boundary and no longer overflow into the status bar. Files without a title display their filename.
Labels in the Source dialog are custom-drawn at 16 px and buttons at 20 px.
Thin Walled is mapped to the corresponding boolean input on the Redshift Standard Material.
Having this property enabled alone on paper/fabric no longer blocks translation.
Other unsupported channels are not silently skipped. Passed 15 offline checks.
Actual C4D/Redshift was not executed.

INSTALLATION

Close Cinema 4D.

Copy the ENTIRE C4DEPO folder into:
C:\Program Files\Maxon Cinema 4D 2027\plugins\

The final path must be plugins\C4DEPO\C4DEPO.pyp.
Remove any previous GSG_Library plugin folder and replace it with the C4DEPO folder. Do not place a second copy of the plugin under a different name in the same plugins folder.

Open C4D. Go to Extensions > C4DEPO or press Shift+C > C4DEPO.

NEW INTERFACE
On the left are separate Sources and Packages sections, in the center is a three-column visual card grid, and on the right are the preview and action buttons. The left and right columns have equal widths.
Select a source first, then a package within that source; switch cards with a single click.
Sources, packages, materials, and the details area (when needed) scroll independently.
Mouse wheel, scrollbar thumb, and keyboard arrow keys (on cards) are supported.
Hovering over long names displays the full name. Details starts collapsed.

Only user-added folders appear as sources. Folders like D:\GSG or D:\Greyscalegorilla are no longer added automatically.
Reset (top bar, to the left of Refresh): after confirmation, clears all sources and the scanned catalog; the plugin opens with an empty library. Files on disk and previews inside D:\C4DEklenti\Onizlemeler are not deleted.
Add folder: give the source a name, select its folder, and click Add.
Update location: appears in the Packages area when a source becomes unreachable; select the moved source's new folder.
Details > Remove source from catalog: removes only the catalog link. This does not delete source files on disk. Sources are not copied.
Refresh rescans sources in the background. A scan may be required on first launch.
Click the bottom status bar to read the full action or error message.

PREVIEW AND ADDING
Visual fallback order: saved custom scene render, package's bundled preview, and finally the source color texture. A source texture is never presented as a material render.
Images are loaded only for visible cards. There is no automatic batch rendering.
Refresh preview uses the Redshift sphere scene utilized by C4D's node preview (studio HDRI lighting, identical camera and background):
\Redshift\res\materialpreview\sphere.c4d
The scene is read-only and never saved. Previews are rendered at 512 px (approx. 4 seconds for Craft Soap 012 inside C4D). Old previews are considered invalid in this version; each material requires re-rendering.
Generated PNG previews are stored in D:\C4DEklenti\Onizlemeler (prior to 1.0.7, they were stored directly in D:\C4DEklenti); the image cache limit is 200 MB.
Redshift's own texture cache is separate. In-memory images are capped at 512 px, with a maximum of 56 entries kept.

Add material adds the Redshift material to the Material Manager. It does not automatically assign it to the selected object. For Model and HDRI entries, the button changes to Add to scene. Utility maps are not added as materials.

For texture-only materials (without USD): the scatteringweight map connects to Subsurface weight, the base color texture connects to Subsurface color if no separate subsurface color exists, and the scatteringdistancescale map connects to Subsurface Radius color.

DATA AND COMPATIBILITY
Existing source settings are read from C4D Preferences\GSG_Library.
sources.json: source paths and display names. catalog.json: scanned entries.
The plugin does not write catalogs, font bitmaps, or previews into Program Files.
Type filtering is available; search, favorites, and recents have not been added.
Fonts are custom-loaded in-process; no fonts are installed to Windows and pip is not required.
Inter Regular/SemiBold and the SIL Open Font License are located under res\fonts.
If they fail to load, Windows Segoe UI is used, falling back to the C4D font on text-drawing errors.
Add source, update location, remove, and reset dialogs are custom-drawn; only the folder picker and window title bar belong to the OS.

This release is a UI and converter update. Not every USD/MaterialX graph is supported. Sheen, basic Coat, Transmission (glass), Emission, and Thin Film are supported: transmission -> Refraction (weight, color, extra roughness, depth converted to cm, scatter color and direction), emission -> Emission, thin film -> Thin Film (nm). Dispersion, textured transmission_depth, and unknown nodes report an error. "thinfilm" maps in texture-only materials are not used.
.tx viewing and translation depend on C4D/Redshift file support.

VERIFICATION SCOPE
C4D was not opened, the plugin was not installed inside C4D, and no actual Redshift renders were taken.
Python syntax, navigation, window-position-independent click coordinates, scrolling, keyboard input, source settings, and non-duplication of files were verified outside C4D.
The offline UI preview was generated from the same drawing commands; this image is not proof of execution inside actual C4D. C4D testing is left to the user.

The development plugin ID was kept as 1000001. If an ID conflict occurs, the Python Console provides details. A unique Maxon ID is required for public distribution.

Sources:
Maxon Python SDK: https://developers.maxon.net/docs/py/2027_0_0/modules/c4d.gui/GeUserArea/index.html
Inter 4.1: https://github.com/rsms/inter/releases/tag/v4.1
