# Desert Landscape Studio update

Copy the files in this folder into your current Desert Landscape Studio folder. Keep your existing assets, materials, and saved garden designs there. Or run this folder as a separate copy and open your existing design with **File → Open design**.

On MX Linux, open a terminal in the folder and run `python3 desert_landscape.py`. Run `python3 plant_csv_manager.py` to work on the plant CSV by itself. The standalone manager opens the organized CSV at startup. The existing app uses Tkinter, and Pillow enables image features including PNG export.

## Plant catalog

- The organized CSV contains all 37 original entries and their embedded artwork. It groups records by category and botanical name. Artwork variants have individual display names.
- In the CSV Manager, use the category dropdown and search field, or click a column heading to sort. In the main studio, use **Plant database → Import CSV** to merge the organized CSV into the open catalog. Import replaces rows with matching display names. Use **Save As** if you want to keep a separate copy of your design after importing.
- Select one plant and click **Plant information** to see native range, habitat, USDA hardiness, growing notes and source links. A starter set of species has sourced information. Use the Kew or hardiness search buttons for other entries, then enter the verified details and source links. You can read and edit saved details offline. AMWUA cold-hardiness temperatures are recorded in growing notes, independently of USDA zone ratings.
- The identification notes flag common-name and scientific-name conflicts for Mexican palo verde, Palo Brea and the entry labeled “Chilieant mesquite.” Verify the identity using the original image or label. The three source rows retain their original names and scientific names.
- Click **Apply** to record plant information, then **Save CSV as** in the CSV Manager, **Save design** for the current studio project, or **Plant database → Save reusable libraries** for future projects.

## Structure catalog and layer

Open the **Structures** tab, select a pool, deck, porch or other template, and click the plan where you want its upper-left corner. Templates place rectangular footprints in feet. To move one, choose **Select** and drag. Use **Object details** to edit a placed structure’s coordinates, height, color, and notes. The project saves placed structures with the rest of the design.

Add or edit templates in the Structures tab. Edits are saved to `~/.desert_landscape_studio/structures.csv`. The bundled `structures.csv` supplies the starter templates. Use **View → Structures layer** to control visibility on the plan, PNG and SVG exports, and the 3D preview. The 3D preview uses simple blocks and flat footprints.

### Deck artwork and image layers

Install Pillow for image artwork rotation and PNG export. On MX Linux
with system Python, install `python3-pil` and `python3-pil.imagetk`.

- To attach a drawing to an existing Wood Deck or other structure, select
  the object on the plan, open **Object details → Browse image…**, select
  your drawing, then click **Apply**. The image fits the structure's
  footprint. **Rotation (clockwise degrees)** rotates it about its center.
  The coordinates are in feet, and the two endpoints set the image bounds
  before rotation. Set opacity below 100% to see through the image.
- For independent overlays, open **Image layers → Add image…**. Each image
  gets its own named layer, initially centered on the plan. Drag it to move
  it or use **Image details…** for exact coordinates, renaming, rotation,
  opacity, or replacing the picture.
- Use **Move layer up/down** to stack images within the same group.
  **Above / below plants** switches between the two groups. You can hide
  or lock each layer. Locking protects it from canvas selection and drag;
  the layer remains editable through the list.
- Save the plan normally. The plan file embeds the pictures. Visible artwork
  appears in top-down PNG and SVG exports. The 3D preview uses the rotated
  structure footprint and its solid color. Independent image layers are
  top-down references. Older releases cannot open plans containing the new
  image-layer objects.

### Reuse deck and pool artwork in other designs

The **Structures** tab is the reusable catalog for decks, pools and other
structures. Select a deck or an independent image on the plan, then click
**Structures → Save plan object as template…**. Give it a distinct name and
set **type** to Deck or Pool as appropriate. The template includes the
artwork, default dimensions, rotation and opacity. You can also attach an
image directly via **Add template…** or **Edit selected template…**.

In another design, select that template, click **Place selected**, and
click the plan to place a copy. Templates are shared across your designs
on the same computer. For a backup or to transfer them to another computer,
copy `~/.desert_landscape_studio/structures.csv` while Studio is closed.
This CSV includes the artwork. Changes to a template affect future
placements. Existing placed objects have their own copies.

### Move, rotate, or mirror an object

Choose **Select**, click an object, then open **Transform**. You can move it
by a precise number of feet, rotate clockwise by any angle (use negative
degrees for counterclockwise), or use either mirror direction. You can
also drag selected objects to move them. Unlock locked image layers before
transforming them. Undo and Redo cover these changes.

For artwork, **Flip horizontally** mirrors left and right along the
image's own axes, and **Flip vertically** mirrors top and bottom. A
solid-color rectangle or circle may look the same after a flip.
Ground textures remain tiled in plan coordinates while their boundaries
rotate or mirror. The 3D preview displays geometry and uses its existing
simplified artwork rules.

### Snap, measure, and dimension

- Turn on **Object snap** above the plan. Move over a corner, endpoint,
  midpoint, center, or crossing of straight edges to see a labeled marker.
  Round plant and ground outlines also offer four edge points. When there is
  no nearby object snap, the grid snap setting applies. Set **Grid snap (ft)**
  to zero for free placement between snap points.
- Choose **Measure** and click two points. The status bar shows the distance
  in feet and inches. Press **Esc** to cancel after picking the first point.
- Choose **Dimension** and click two points to add a permanent dimension with
  end ticks. It measures between the picked points and stays visible with
  plant labels turned off. Select it to move or delete it, or use Undo.
  Dimensions are saved in the design and included in PNG and SVG exports.
  They stay where you place them when you move nearby plants or structures.
