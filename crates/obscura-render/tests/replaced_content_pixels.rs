#![cfg(feature = "paint")]

use obscura_dom::{parse_html, tree::NodeId};
use obscura_render::{
    paint_prepared_with_scroll_and_surface_color_and_canvas_surfaces, prepare_dom,
    CanvasSurface, CanvasSurfaceSource, Pixmap, RenderResourceCache,
};
use std::collections::HashMap;

const RED: [u8; 4] = [255, 0, 0, 255];
const GREEN: [u8; 4] = [0, 128, 0, 255];
const BLUE: [u8; 4] = [0, 0, 255, 255];
const WHITE: [u8; 4] = [255, 255, 255, 255];
const SOURCE: &str = "data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='40'%20height='20'%3E%3Crect%20width='40'%20height='20'%20fill='red'/%3E%3C/svg%3E";

struct SolidCanvas(Vec<u8>);
impl CanvasSurfaceSource for SolidCanvas {
    fn surface(&self, _node: NodeId) -> Option<CanvasSurface<'_>> {
        CanvasSurface::from_rgba8(40, 20, &self.0)
    }
}

fn element(kind: &str, style: &str) -> String {
    match kind {
        "img" => format!(r#"<img alt="" src="{SOURCE}" style="{style}">"#),
        "video" => format!(r#"<video poster="{SOURCE}" style="{style}"></video>"#),
        "canvas" => format!(r#"<canvas width="40" height="20" style="{style}"></canvas>"#),
        _ => panic!("unknown fixture kind"),
    }
}

fn render(markup: &str, width: u32, height: u32) -> Pixmap {
    let tree = parse_html(&format!(
        "<!doctype html><style>html,body{{margin:0;background:white}}</style>{markup}"
    ));
    let mut cache = RenderResourceCache::default();
    let mut prepared = prepare_dom(&tree, (width as f32, height as f32), None, &mut cache)
        .expect("prepare deterministic replaced-content fixture");
    let scroll = prepared.resolve_scroll_state(&tree, (0.0, 0.0), &HashMap::new());
    let surfaces = SolidCanvas(RED.repeat(40 * 20));
    paint_prepared_with_scroll_and_surface_color_and_canvas_surfaces(
        &tree, &mut prepared, &mut cache, &scroll, WHITE, &surfaces,
    ).expect("paint deterministic replaced-content fixture")
}

fn assert_pixels(image: &Pixmap, label: &str, expected: impl Fn(u32, u32) -> [u8; 4]) {
    for y in 0..image.height() {
        for x in 0..image.width() {
            let offset = ((y * image.width() + x) * 4) as usize;
            assert_eq!(&image.data()[offset..offset + 4], &expected(x, y), "{label}: ({x},{y})");
        }
    }
}

#[test]
fn replaced_pixels_preserve_padding_and_border_for_both_box_sizing_modes() {
    for kind in ["img", "video", "canvas"] {
        for (sizing, width, height) in [("content-box", 40, 24), ("border-box", 60, 44)] {
            let style = format!("position:absolute;left:10px;top:12px;display:block;box-sizing:{sizing};width:{width}px;height:{height}px;padding:6px;border:4px solid blue;background:green");
            let image = render(&element(kind, &style), 100, 80);
            assert_pixels(&image, &format!("{kind} {sizing}"), |x, y| {
                if (20..60).contains(&x) && (22..46).contains(&y) { RED }
                else if (14..66).contains(&x) && (16..52).contains(&y) { GREEN }
                else if (10..70).contains(&x) && (12..56).contains(&y) { BLUE }
                else { WHITE }
            });
        }
    }
}

#[test]
fn object_fit_contain_letterboxes_inside_the_content_box() {
    for kind in ["img", "video", "canvas"] {
        let image = render(&element(kind, "display:block;width:40px;height:40px;padding:6px;border:4px solid blue;background:green;object-fit:contain"), 80, 80);
        assert_pixels(&image, kind, |x, y| {
            if (10..50).contains(&x) && (20..40).contains(&y) { RED }
            else if (4..56).contains(&x) && (4..56).contains(&y) { GREEN }
            else if x < 60 && y < 60 { BLUE }
            else { WHITE }
        });
    }
}

#[test]
fn positive_object_position_cannot_escape_right_or_bottom_content_edges() {
    for kind in ["img", "video", "canvas"] {
        let image = render(&element(kind, "display:block;width:40px;height:40px;background:green;object-fit:none;object-position:30px 30px"), 80, 80);
        assert_pixels(&image, kind, |x, y| {
            if (30..40).contains(&x) && (30..40).contains(&y) { RED }
            else if x < 40 && y < 40 { GREEN }
            else { WHITE }
        });
    }
}

#[test]
fn rounded_replaced_content_keeps_original_corners_after_ancestor_clipping() {
    for kind in ["img", "video", "canvas"] {
        let full = render(&element(kind, "display:block;width:60px;height:40px;border-radius:12px"), 60, 40);
        let shifted = element(kind, "position:absolute;left:-30px;top:0;display:block;width:60px;height:40px;border-radius:12px");
        let clipped = render(&format!("<div style='position:relative;width:30px;height:40px;overflow:hidden'>{shifted}</div>"), 40, 50);
        assert_pixels(&clipped, kind, |x, y| {
            if x < 30 && y < 40 {
                let offset = ((y * 60 + x + 30) * 4) as usize;
                full.data()[offset..offset + 4].try_into().unwrap()
            } else { WHITE }
        });
        assert_eq!(clipped.pixel(0, 0), Some(tiny_skia::PremultipliedColorU8::from_rgba(255, 0, 0, 255).unwrap()), "ancestor clipping must not create a top-left rounded corner for {kind}");
    }
}

#[test]
fn rounded_content_clip_is_inset_by_asymmetric_padding_and_border() {
    for kind in ["img", "video", "canvas"] {
        let image = render(&element(kind, "display:block;width:60px;height:40px;padding:4px 10px;border:6px solid blue;border-radius:20px;background:green"), 100, 80);
        assert_eq!(image.pixel(46, 30).unwrap().red(), 255, "content center {kind}");
        assert_eq!(image.pixel(46, 7).unwrap().green(), 128, "padding remains visible {kind}");
        assert_eq!(image.pixel(46, 2).unwrap().blue(), 255, "border remains visible {kind}");
        assert_eq!(image.pixel(16, 10).unwrap().green(), 128, "rounded inner content corner {kind}");
        assert_eq!(image.pixel(46, 10).unwrap().red(), 255, "top content edge {kind}");
    }
}
