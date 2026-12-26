# Special Dimensions 3D

Special Dimensions 3D is an IngeTrazo plugin for perimeter, arc, radius,
diameter, and angle dimensions drawn as solid 3D geometry. Lines, arrows,
symbols, frames, and text all have real width and height, so the annotation
remains visible and exportable in 3D environments and viewers, including
GLB workflows.

The panel is pinned in the IngeTrazo plugin windows and is the only
configuration field for creating a dimension: no second configuration
dialog opens. Its controls are arranged in three columns, so the panel
stays short. Dialogs remain only for creating, editing, and moving guides.

<img width="640" height="530" alt="Special Dim" src="https://github.com/user-attachments/assets/31e34074-54f1-43bb-af4f-49793e1c8920" />

## Guides: continue curves and guides

Dimensions are measured from persistent guide lines and guide arcs stored
in the file. Segmented arcs are recognized as continuous arcs, so a curve
drawn as many short edges becomes one guide arc.

- **Convert line** turns selected edges or faces into guides, including
  segmented arcs.
- **Edit**, **Rename**, **Move guide**, **Duplicate**, **Delete**, and
  **Delete all** manage the guides in the list.
- **Arc + Line** and **Arc - Line** extend or shorten a guide arc by a
  guide line.
- **Show guide lines to select** shows or hides the guide overlay in the
  viewport.
- Guides belong to the specific file and follow the active document;
  switching tabs does not mix guides between open files.

### Closing a perimeter

Guide endpoints closer than the **Close tolerance** (0.005 by default)
count as one joint, so a perimeter closes even when its endpoints miss
each other by a small gap, without changing the stored guides.

**Regen / close guides** makes the closure permanent: it snaps near
endpoints of the selected guides together, or of all guides when none is
selected. A line endpoint meeting an arc moves exactly onto the arc, whose
center and radius do not change; line-only joints meet at their centroid,
and arc joints rotate their endpoints keeping center and radius. The
status line reports how many joints closed and the largest gap found. A
gap larger than the tolerance is never invented away: if a perimeter still
does not close, the message reports the nearest open gap so the tolerance
can be raised or the missing guide added.

## Dimension types

- **Perimeter** of closed guide loops, optionally including hole
  perimeters.
- **Arc length** of a guide arc.
- **Arc radius** and **Circle radius**, with a center mark and an arrow on
  the arc.
- **Circle diameter**, with arrows at both ends.
- **Angle between guide lines**, from two guide lines.
- **Arc sweep angle**, with arrows tangent to the arc ends.

Angles can be shown in decimal degrees or in degrees-minutes-seconds.
Decimal places are configurable, and the system unit can be shown or
omitted in the result. Control labels carry no unit, because the unit
depends on the user's system configuration; values are converted with the
IngeTrazo unit settings.

## Leader patterns

The start and end patterns of the leader line are chosen independently:

- None
- Rectangle
- Rounded rectangle
- Ellipse
- Open arrow
- Closed arrow
- Open dot
- Closed dot
- Bracket
- Brace
- Parenthesis
- Bar

Frames and embrace patterns are sized from the measured text, including
multiline text blocks, so the text fits inside its frame or between its
embrace symbols. The text margin, frame line width, and symbol scale are
configurable. The brace is drawn as a smooth sampled curve.

Bracket, brace, parenthesis, and bar can embrace the text as a start and
end pair (**Start and end (pair)**), or show the start symbol only
(**Start only**), before the text, with no closing symbol after it.

The frame background can be filled with a chosen color; choosing a frame
fill color turns the fill on. The fill is clipped by the pattern shape:
its edge follows the brace or parenthesis curve, the bracket spine, or
the bar, and it reaches the extremes of the symbol, so no part of the
pattern is left outside the filled field. In a rectangle, rounded
rectangle, or ellipse, the fill reaches the inner extremes of the frame.
The frame fill clearance sets the minimum gap kept between the text and
the edge of the fill, as a multiple of the text height; a larger clearance
grows the pattern with it, so the fill never escapes the shape that clips
it.

**Underline text box** draws a solid underline under the full width of the
text box, frame, or embrace pattern, including Start only.

The full opening angle of open and closed arrows is configurable. It starts
at 18.2 degrees and changes the arrow base width while keeping the arrow
length. The start arrow and the end arrow can independently be kept normal
to the reference plane or follow the real leader segment in space.

A closed perimeter has no measured end, so its end arrow sits at the text
end of the leader. **End arrow distance from text** sets how far its tip
stays from the text box; at zero it touches the box. In the other dimension
types the end symbol stays at the measured end.

## Leader shapes

- **Straight** draws the leader as a straight solid line.
- **Sectionable lines** divides the leader into separate solid sections
  with configurable section length and gap, measured along the leader path.
- **Tangential curve** draws a curve tangent at the origin and at the
  text. Curve bulge and curve segments control its offset and sampling.
- **Hidden (arrows only)** hides the leader line and keeps only the end
  symbols and text.

Line width and line height of the solid annotation lines are independent
controls.

## Text and placement

- Multiline text prefix and an optional multiline note below the measure.
- CAD-style text justification: the nine attachment points TL, TC, TR,
  ML, MC, MR, BL, BC, and BR, plus full justification.
- Configurable text height, text extrusion, and font. An empty or system
  default font is replaced by a usable font instead of failing to create
  3D text.
- Offset places the dimension outside the object with positive values and
  inside it with negative values, measured from the center of the object,
  arc, circle, or perimeter. The view can be a standard plane or the
  current camera plane.
- Annotation color can be a custom color or the layer color, and the
  generated dimension can be placed on a chosen layer.

## Moving and updating

- **Create dimension** sits above the Move group in the panel.
- The text can be dragged directly in the viewport, or moved precisely
  with **Text only** and Move X, Y, and Z; **Reset text position** returns
  it. The displacement is stored with the dimension and survives updating,
  saving, and reopening the file.
- **Load selected** loads a generated dimension's settings into the panel.
- **Update selected / all** with a selection applies all current panel
  settings to the selected dimension without losing its mode, guides,
  prefix, note, or text displacement. With no selection, each dimension
  rebuilds with its own stored settings. A dimension whose guide was
  deleted is reported as an orphan in the status line and does not block
  updating the others.

## Dimension styles

A dimension style stores the panel preferences, including its XY, XZ, or YZ
style plane and the close tolerance. Styles are saved in the specific
IngeTrazo file, never in the program: the panel follows the active
document, and a style saved in one file does not appear in another file.
Save the file to keep its styles with it. The dimension mode, guides,
prefix, note, and text displacement stay outside the style, so applying a
style never erases the chosen measurement.

Styles can be saved, applied, and deleted in the panel, with Save before
Apply. The Default style cannot be overwritten or deleted. A style can
also be exported to a JSON file and imported into another file; importing
writes the style only into the current file.

## Installation

Copy `special_dimensions_3d.py` into one of the IngeTrazo plugin folders:

- `C:\Program Files\IngeTrazo\_internal\plugins`
- `C:\Users\User\AppData\Roaming\ingetrazo\plugins`

Restart IngeTrazo. The Special Dimensions panel appears in the plugin
windows. Keep only one copy of the plugin installed: if an older copy
exists in the other plugin folder, remove it so two versions do not compete
for the panel.

## Usage

1. Select the edges of a curve, arc, or contour and choose **Convert line**
   to create guides, or add guides directly in the panel.
2. Choose the dimension type and its guides, then configure patterns,
   leader shape, text, and settings in the panel.
3. Choose **Create dimension**.
4. To change a generated dimension, select it, load it with **Load
   selected**, adjust the settings, and use **Update selected / all**; drag
   its text or move it numerically from the Move group.
5. If a perimeter does not close, raise **Close tolerance** or select its
   guides and choose **Regen / close guides**, then update the dimension.

## License

GPL-3.0-or-later. See the SPDX identifier at the top of
`special_dimensions_3d.py`.

