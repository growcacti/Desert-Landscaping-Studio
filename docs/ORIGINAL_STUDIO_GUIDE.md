# Desert Landscape Studio

A Python/Tkinter desktop concept planner for desert landscape design classes. Runs offline on Linux and Windows. This is an independent teaching tool, not an official Desert Botanical Garden application.

## Start on MX Linux

Extract this ZIP, open its folder, and run `start_linux.sh` (mark executable in Properties → Permissions if necessary). Or open a terminal in the folder and enter:

```
python3 desert_landscape.py
```

If Tkinter is missing, install `python3-tk` using MX Package Installer. No pip packages are required. On Windows, install Python with Tcl/Tk support and double-click `start_windows.bat`.

## First design

1. File → Open design → `sample_garden.json`, or start an empty design.
2. Site settings: set plot width/depth in feet, location, UTC offset and north. Phoenix defaults are approximate, not a survey of the garden. `north` is the clockwise compass bearing of the top of the plan: 0 means north-up, 90 means east-up. Coordinates increase right and down.
3. Select a plant in the left library, then click to place it. Repeat clicks plant more copies. Colored circles represent mature spread, not installation size.
4. Select Bed, Building, Boulder or Irrigation and drag a rectangle. Paths and measurements are straight segments drawn by dragging. Labels are placed with a click.
5. Select mode lets you click and drag objects. Double-click, or use Object details, for exact coordinates, labels, plant dimensions, path width, building height and irrigation zone. Delete and Duplicate act on the selection.
6. Use Fit, zoom buttons/mouse wheel, middle-button drag to pan. Set Snap to 0 for free placement. Undo/Redo apply to drawing and site changes, not database edits.
7. Choose a season, drag the time slider, or enter a date as YYYY-MM-DD and click Update. The four curves show seasonal solar elevations. The readout gives elevation above horizon and azimuth clockwise from true north. Objects cast illustrative shadows opposite the sun. Below-horizon times have no shadows.
8. Student review lists mature-size overlaps/site-boundary crossings and discussion prompts.
9. Save a JSON design to preserve the plan and current plant database together. Export SVG for printing through a browser/Inkscape, and CSV for a plant schedule. SVG is a simplified plan without the sun panel/shadows; boulders export as bounding rectangles. It is not a DWG/DXF file.

## Add plants and build a database

Plant database → Add plant or Edit selected catalog plant opens an editable form. Available categories are Tree, Cactus, Shrub, Accent, Groundcover. Use hex colors, e.g. #88aa66. Add notes, water needs, exposure and reference links. Export database CSV to keep a reusable catalog. `desert_plants.csv` is included as a template.

Import CSV merges records into the library; a matching common name replaces that catalog record. Import is validated before applying. Required columns:

`name,botanical,category,spread_ft,height_ft,water,sun,color,notes,source`

Dimensions must be positive feet and colors six-digit hex. The optional image column carries embedded PNG data. CSV can be edited in LibreOffice Calc; export UTF-8 CSV with a comma separator. Existing placed plants retain their own snapshot of the species data: editing/importing the catalog affects future placements. Edit individual placed plants using Object details. Save the project or export the catalog after database edits. New design retains the current catalog; opening a project loads its saved catalog.

The original 20 records are illustrative, manually assembled teaching defaults. They are not a downloaded or verified horticultural database. Mature dimensions depend on conditions and management. The water labels are relative, not irrigation volumes; “Low” does not mean no establishment water. Confirm species, provenance, mature size, frost tolerance, exposure and suitability with your instructor/local references.

Use the built-in AMWUA link to research plants. The application does not scrape websites or automatically download their catalogs. You can create a CSV from data you have permission to use, using the template above. Internet is needed only for opening reference websites.

## Sun model and limitations

Season curves use representative dates March 20, June 21, September 22 and December 21 in the selected year; these are not computed equinox/solstice instants. The model implements NOAA's fractional-year equation-of-time and declination approximation, including longitude and UTC offset. UTC−7 is appropriate for Phoenix year-round. Set the offset manually for locations with daylight saving. Elevation is geometric and ignores refraction, terrain and nearby obstructions. Tree shadows use a solid, ground-level mature canopy approximation displaced by height/tan(elevation); trees are not opaque cylinders in reality. Low-sun shadows may extend far off the plan. No leaf-on/off, irradiance, heat, annual shade exposure or automatic sun-suitability analysis is calculated.

Plan distances and plant sizes are feet only. The planner has rectangular beds/zones and straight paths; it does not provide freeform polygons, photo tracing, CAD import, 3D rendering, grading, construction details, hydraulics or a measured irrigation design. Assign plant zones manually in Object details; drawing a zone rectangle does not assign its enclosed plants. No water-use totals are inferred. Review overlaps as teaching prompts, not automatic design failures.

## Suggested student exercise: convert a landscape

Record an existing landscape and site dimensions. Save an “existing” design, then Save as a “proposed” version. Explain plant removals/retention in labels and site notes. Group proposed plants by water needs, account for mature spread and clearances, compare afternoon sun in summer/winter, and describe infiltration areas and establishment irrigation. Export a plan and schedule for instructor review. Building/object heights and dimensions need to be measured for meaningful comparisons.

## References

- AMWUA, Landscape Plants for the Arizona Desert: https://www.amwua.org/plants
- NOAA solar approximation: https://gml.noaa.gov/grad/solcalc/solareqns.PDF
- Arizona Department of Water Resources landscaping resources: https://www.azwater.gov/conservation/landscaping

## About the conversion

The supplied Cad_Program.py has syntax errors and imports missing helper modules. This version rebuilds the CAD-style canvas workflow as a self-contained landscape planner; it does not depend on or execute that file, nor import its pickle drawings. The original file is unchanged.

## Dark mode and your plant artwork (updated version)

Dark mode is enabled at launch. Toggle **Dark mode** on the toolbar or in View to switch between dark and light interfaces. The plan canvas, library, entry fields, menus, object forms, review window and seasonal sun chart follow the selected theme. Native operating-system file/message dialogs may retain the system theme.

All 11 supplied PNGs are bundled unmodified under `assets/`. The earlier artwork catalog had 23 records, including palm, cholla and unidentified desert-plant artwork entries. These three additions use provisional sizes and no confirmed botanical identity. Artwork assignments are based on the supplied filenames, not botanical verification. Alternate ironwood and prickly-pear images, plus the combined ironwood/palo-verde picture, are included in the image picker.

- Select a library plant to see its image preview; click the plan to place it.
- **Plant database → Edit selected catalog plant**: use the **image** dropdown to pick included artwork, or **Browse PNG…** to add your own. Select **No image** for a plain plant symbol.
- **Object details** changes the image of a plant already in the drawing. Catalog edits affect future placements.
- Toggle **Plant artwork** above the plan or in View to switch images on/off.
- The dashed circle represents mature spread. Side-view artwork is a visual symbol fitted inside that footprint, not a top-down canopy or a 3D model. Images retain their proportions and transparency. Shadows remain approximate geometry rather than image silhouettes.
- Plant images are embedded in saved JSON projects and exported CSV catalogs/SVG plans, so those files carry the images with them. The `image` CSV column contains encoded PNG data; leave it unchanged in a spreadsheet. Older projects/CSVs without this column still open/import with plain plant symbols. You can assign an included image afterward.
- The updated `sample_garden.json` demonstrates the artwork. Existing saved designs are not overwritten when you extract the update.

The program uses Tkinter for PNG display without extra packages. Optional Pillow improves exact image sizing (nearest-neighbor scaling preserves the supplied pixel art). On MX Linux, `python3-pil` and `python3-pil.imagetk` can be installed through MX Package Installer. They are optional; no pip installation is required.

## Ground layer, more plants and asset imports 

The starter catalog now has **32 plant/artwork entries** and **18 gravel material textures** from the supplied packs. New plant artwork includes agaves, jojoba, ironwood, palo verde, a cactus and additional tree variants. Records based only on artwork have provisional dimensions and unconfirmed botanical identity; edit them before using them as plant specifications.

### Add gravel or another ground finish

1. Open the **Ground** tab beside Plants. Select a material to preview it. Scroll the material list for all 18 choices.
2. Click **Cover entire site**, or use the **Ground** drawing tool and drag a rectangle for a smaller area.
3. Ground rectangles always render underneath plants, buildings, paths and other plan objects, even when added later. Ground rectangles overlay one another in creation order; a later ground rectangle covers an earlier one visually. Beds remain opaque and can hide ground below them.
4. Use **Select**, click the ground area, then **Object details**. Enter its exact coordinates, finish thickness (`finish_in`) and supporting-base thickness (`base_in`) in inches. Record subgrade, edging and drainage notes. The initial finish of 2 inches and base of 0 are placeholders, not construction recommendations.
5. To replace a ground material, select its rectangle in Select mode, choose the replacement in the Ground library, then click **Apply to selected ground**. To add a completely new material, click **Add material**, name it and use Browse image to choose a texture.
6. Export **File → Export ground quantities CSV**. It lists each rectangle's area, finish/base depths, separate finish/base volumes in cubic yards, and your construction notes. Calculations use area × depth / 324 for square feet and inches. They exclude waste, compaction allowances, excavation, plant cutouts and purchasing/tonnage conversions. Rectangles outside the site are not clipped in the quantity calculation.

Overlapping ground areas are counted separately in quantities, including a whole-site layer with smaller overlays. Adjust rectangles for non-overlapping takeoffs. The SVG export includes embedded material texture patterns behind the plant plan. Texture repetition is illustrative, not a measured representation of stone size. Choose the ground shape using the controls described below.

Gravel imagery represents the surface finish. Actual stability depends on site conditions and the specified supporting construction. This application records your intended layers and notes; it does not evaluate soil bearing, slope, compaction, runoff, accessible walking surfaces or structural safety. Have the instructor/site professional confirm those details.

### Add your own plants and assets

- **Add plant** creates a botanical catalog record with your name, category, mature dimensions, exposure, water needs and notes. Use its image picker to assign a bundled image or **Browse image** to use your own.
- **Import plant images / ZIP** accepts multiple PNG files or a ZIP of plant images, adding a separate provisional record for each distinct image. Edit these records to identify the species, category and dimensions. JPEG imports are supported when optional Pillow is installed.
- **Ground → Import material images / ZIP** similarly creates new material records from gravel, paving, mulch or other texture images.
- **Save reusable libraries** retains your current plants and materials on this computer for future sessions. Additions and edits are not automatically saved to that reusable library. Save your design too: project JSON files include their own catalogs, material records and all embedded images, so they can be moved to another computer. Loading an older project uses its saved plants and adds the bundled ground materials when it has none. To bring the current bundled plants into an older project, import the supplied `desert_plants.csv` (matching names are replaced).
- Archive imports read images in memory, without extracting archive paths. Limits: 200 image entries, 60 MB total uncompressed per ZIP, 4 MB per image and 4096 pixels per dimension. With Pillow, imported pictures are converted to embedded PNG thumbnails up to 512 pixels. Import dialogs report unreadable images; a PNG-only setup can still use all bundled plant/ground assets.

### Validation of this update

The native Tkinter application was launched on a Linux desktop. Startup, dark/light switching, the textured sample garden, object-detail forms, zoom/pan clipping, image toggle, reusable-library round trip, embedded-image project saving, SVG texture patterns, ground quantity CSV and both uploaded ZIP import paths passed checks. Scrollbars were added to both libraries. Native system dialogs may keep the desktop theme.

## Ground shapes and PNG export

Select a material in the **Ground** tab and choose a **Shape**.

- **Rectangle** — Drag between opposite corners.
- **Circle** — Drag from the center to the edge.
- **Polygon** — Click the corners in order, then click **Finish** or press **Enter**.
- **Freehand** — Hold the mouse button, trace an outline and release to close it.

Press **Esc** to cancel a shape. Use **Select** to move a finished shape, or open **Object details** to edit a circle’s radius or a freeform outline’s coordinates. Enter polygon coordinates as space-separated `x,y` pairs in feet. Trace around the boundary in order and avoid crossing it. Overlapping areas are counted separately in material quantities.

Choose **File → Export plan PNG** and enter the desired pixel count for the longer side of the site. The export includes the full site, ground textures, plant artwork and labels when enabled, a title, dimensions and a north arrow. It clips objects at the site boundary and omits the editor grid and sun overlay. PNG export and on-screen texture fills for the new shapes use Pillow. On MX Linux, install `python3-pil` and `python3-pil.imagetk` through MX Package Installer. In a Python virtual environment, use `python -m pip install Pillow`. Without Pillow, circles and freeform shapes display in their material color and can still be exported as textured SVG. Older saved rectangular ground areas open as before.

## Plan navigation, asset gallery and plant templates

Use the scrollbar below the plan to pan horizontally and the scrollbar on its right to pan vertically. Zoom in to work on a small area, then use either scrollbar to reach another part of the site. **Fit** returns to the whole site.

Open **Asset gallery** from the Plants panel or the **View** menu. Search by name, filter by source, and use **Previous** and **Next** to browse thumbnails. **Browse images** loads previews from local PNG files, ZIP packs and JPEGs when Pillow is installed. Select a thumbnail and choose an action:

- **Select for drawing** prepares an existing catalog plant or ground material for placement on the plan.
- **Add as plant** opens a plant template with the chosen image and category.
- **Copy selected plant with image** uses the currently selected plant's details and the gallery image. Select the source plant in the main library before opening the gallery.
- **Add as material** opens a ground material form with the chosen image.

The **Add plant** menu has Tree, Cactus, Shrub, Accent and Groundcover templates. The dimensions are editable placeholders. **Copy selected plant** retains the original plant's dimensions and other fields. Use **Gallery** in the form to pick different artwork, enter a distinct name and click **Apply**. The saved plant is ready to place on the plan.

## Separate Plant CSV Manager

On MX Linux, run `./start_csv_manager.sh` from the extracted folder or run `python3 plant_csv_manager.py`. On Windows, open `start_csv_manager.bat`. The manager works with the studio's plant catalog CSV format, including embedded artwork.

1. Use **Open CSV** to start with a catalog, or **Merge CSV files** to combine several files into the working list.
2. Choose how to handle plants with the same name before merging. **Keep both variants** is the default and gives differing rows numbered names. You can also keep the existing row or use the incoming row. Matching uses the plant name without regard to letter case.
3. Search the table and add, edit or remove rows as needed. Use **Save CSV as** to write the result.
4. In the studio, choose **Plant database → Import CSV** and open the saved catalog. Incoming rows with the same names replace the studio's existing rows.

The CSV manager edits catalogs independently. Placed plants are part of a landscape design file.
