# River reference analysis

Status: the visuals in commit d3aad7f68 were rejected in review. This analysis
replaces the assumption that the remaining issue could be fixed with another
coverage threshold or foam texture. No new material is accepted by this note.

## Inspected reference set

1. **Bend at Middle Prong**, Dusty Doddridge, Great Smoky Mountains, page 12 of
   [Depth of Field Series](https://static1.squarespace.com/static/5487aae9e4b0427fd0994dbd/t/5494fad7e4b027d892318fa3/1419049687844/smokies_dof_dustydoddridge.pdf#page=12).
   The white flow concentrates at individual steps and narrow passages. Broad
   darker water remains between them. The paths split around rocks and reunite;
   there is no equally bright outline at every wet bank. Use this for the
   spatial composition of a forest stream, rather than copying its smooth
   photographic water into a realtime surface mask.
2. **Rock, eddy and recirculating wave photographs**, pages 1-3 of
   [Water Safety New Zealand: River Features](https://cdn.fld.nz/uploads/sites/watersafety/files/PDFs/Resources_Section/River_Features_Facts.pdf).
   The photos and diagrams distinguish an upstream buffer wave, a downstream
   eddy, and a breaking recirculating wave over a submerged obstruction. These
   have different footprints; a rock is not simply a circular foam emitter.
   The white breaking region is anchored to the obstruction while its material
   changes and water passes through it.
3. **Stream in Big Sur**, figure 10.16, PDF page 9, in the
   [Photographing Nature sample chapter](https://ptgmedia.pearsoncmg.com/images/9780321637543/samplechapter/10_PhotogNature.pdf#page=9).
   The caption explicitly records a 1.6-second exposure. It shows why silky
   white ribbons are a useful motion/composition reference but cannot describe
   the instantaneous structure of water in a game frame. The user's initial
   image has a similar visual treatment; its exact exposure is not known.
4. **Natural foam examples**, lower left of the
   [SEPA foam fact sheet](https://www.sepa.org.uk/about-sepa/contact-us/report-an-environmental-event/foam-on-rivers-lochs-and-coastlines/).
   Persistent surface foam forms irregular accumulations and folded streaks;
   it is distinct from the white appearance of a vigorously aerated rapid.
   The natural examples should not be confused with the separately labelled
   human-activity examples on the same sheet.

The relevant PDF pages were rendered and visually inspected. Additional image
search candidates, including an advertised 1/400-second Pexels photo, are not
used for visual conclusions because their image preview could not be inspected.
No external reference photographs were imported into the renderer as assets.

## Diagnosis of the current result

These are implementation judgments drawn by comparing the reference set with
our actual river captures, not claims made by the cited authors:

* The main failure is representation. The shader draws white coverage over a
  relatively calm, transparent plane. An improved silhouette still reads as
  paint because the water underneath does not visibly churn with it.
* Smooth, stretched value-noise patches produce repeated tongue-like shapes.
  Uniform Worley rims produce a net. Neither is a sufficient model of a rapid.
* Internal detail is too weak relative to the large shapes. Making the edges
  fuzzy leaves the middle of each patch visually flat.
* Placement is too generic: contact distance and turning alone do not establish
  whether the water is actually breaking or only sliding past an obstacle.
* Whole-channel direction is necessary but insufficient. The cached harmonic
  guide cannot represent a closed recirculation behind a rock. It should not be
  described as reproducing realistic eddies.
* Some old review cameras put most of the frame on a rock. They cannot establish
  the quality of a flowing reach and must be supplemented with water-focused
  views. A distant overview cannot validate close foam structure.

## Revised visual target for yavin1b

| Region | Required visual behavior |
| --- | --- |
| Waterfall landing | Compact, irregular, changing churn tied to the impact. Pale aerated water, dark openings and scattered surface froth belong together. |
| Downstream reach | Connected flow paths with changing widths; froth separates into shorter islands, threads and remnants, with clear water between them. |
| Exposed boulder | Different upstream, flank and sheltered downstream zones. The active side follows the current; avoid a uniform contact outline. |
| Submerged ledge | A small anchored breaking region if the geometry supports it; the water and foam move through that region. |
| Quiet bank / gentle bend | Predominantly clear water. Foam can arrive and collect without the whole bank continuously emitting white material. |
| Vegetation / character | Subtle local disturbance. Neither a grass tuft nor ordinary wading should resemble a miniature waterfall. |

The material needs three distinguishable cues: the moving reflective water,
local aerated/churning water, and transported surface foam. They may share
cached inputs and cheap shader work, but cannot all be the same white mask.
A texture can supply internal breakup; it cannot repair incorrect placement,
missing surface agitation or the wrong distinction between these cues.

## Acceptance checks before claiming improvement

* Review the landing, a rock passage and a quieter reach at player-scale
  distance, with cameras centred on water. Compare the same locations and
  light in each material revision.
* Check normal frames for flat white interiors, net repetition and obvious
  stretched stamps. Debug concentration is not a beauty screenshot.
* Check short motion sequences: sources stay tied to geometry, foam travels,
  splits and loses density; the whole source footprint must not drift as a decal.
* Revisit close, grazing and distant views. Stable small detail should filter
  with distance rather than making the close view look like distant LOD.
* Keep runtime work bounded and compare GPU cost with the same cameras. Passing
  compilation, transport tests and timings does not establish visual quality.

A generated texture experiment was archived locally under
`build/river-foam/rejected-mask-prototype/`; it is not an accepted game asset or
part of the committed renderer. Further implementation should follow this
reference analysis rather than treating that mask as the solution.
