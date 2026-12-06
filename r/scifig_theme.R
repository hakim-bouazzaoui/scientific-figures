# scifig_theme.R — Clean-room R publication theme, token bridge, and pure-vector SVG device helpers
#
# Single-source-of-truth companion to `scifig.tokens` and `scifig.compose`.
# Zero hard dependencies beyond base R + grid + ggplot2; optional packages
# (`jsonlite`, `svglite`, `ragg`, `systemfonts`, `consort`, `cowplot`) are
# detected lazily via `requireNamespace()` and never installed silently.

`%||%` <- function(x, y) if (is.null(x) || (length(x) == 1L && is.na(x))) y else x

# ---------------------------------------------------------------------------
# 1. Exact physical unit conversions (journal mm / pt / ggplot2 mm)
# ---------------------------------------------------------------------------
scifig_mm_to_in <- function(mm) as.numeric(mm) / 25.4
scifig_mm_to_pt <- function(mm) as.numeric(mm) * 72.0 / 25.4
scifig_pt_to_in <- function(pt) as.numeric(pt) / 72.0

# Exact ggplot2 `geom_text(size = ...)` and `geom_segment(linewidth = ...)`
# conversions matching Wave 3-5 svglite metric verification.
scifig_pt <- function(pt) as.numeric(pt) / ggplot2::.pt
scifig_lwd <- function(pt) as.numeric(pt) / ((72.27 / 25.4) * 0.75)

# ---------------------------------------------------------------------------
# 2. StyleTokens JSON loader + defaults
# ---------------------------------------------------------------------------
scifig_default_tokens <- function() {
  list(
    schema_version = 1L,
    geometry = list(
      width_mm = 170.0,
      height_mm = 110.0,
      width_pt = 170.0 * 72.0 / 25.4,
      height_pt = 110.0 * 72.0 / 25.4,
      width_in = 170.0 / 25.4,
      height_in = 110.0 / 25.4
    ),
    typography = list(
      resolved_family = "Liberation Sans",
      preferred_stack = c("Arial", "Liberation Sans", "Helvetica", "DejaVu Sans"),
      base_pt = 7.5,
      title_pt = 8.5,
      subtitle_pt = 7.2,
      axis_title_pt = 7.2,
      axis_text_pt = 6.8,
      annotation_pt = 6.5,
      legend_pt = 6.8,
      panel_label_pt = 11.0,
      min_font_pt = 5.5
    ),
    strokes = list(
      axis_pt = 0.55,
      tick_pt = 0.50,
      grid_pt = 0.35,
      hairline_pt = 0.45,
      line_pt = 0.90,
      errorbar_pt = 0.95,
      box_pt = 0.70
    ),
    axes = list(
      top_spine = FALSE,
      right_spine = FALSE,
      tick_direction = "out",
      tick_length_pt = 2.5,
      grid = FALSE,
      legend_frame = FALSE
    ),
    colors = list(
      neutrals = list(
        ink = "#111827",
        slate_dark = "#1E293B",
        slate_mid = "#475569",
        slate_muted = "#64748B",
        hairline = "#CBD5E1",
        grid = "#F1F5F9",
        bg_tint = "#F8FAFC",
        white = "#FFFFFF"
      ),
      semantic = list(
        primary = "#0F4D92",
        secondary = "#B64342",
        accent = "#1F7A8C",
        neutral = "#64748B"
      ),
      discrete_cycle = c("#0F4D92", "#B64342", "#1F7A8C", "#5B4B8A", "#B57614", "#475569")
    ),
    export = list(
      transparent = TRUE,
      background = "transparent",
      dpi = 300L
    )
  )
}

scifig_load_tokens <- function(path = Sys.getenv("SCIFIG_TOKENS_PATH", "")) {
  defaults <- scifig_default_tokens()
  if (!nzchar(path) || !file.exists(path)) {
    return(defaults)
  }
  if (!requireNamespace("jsonlite", quietly = TRUE)) {
    warning("jsonlite not installed; using built-in scifig default tokens.")
    return(defaults)
  }
  loaded <- jsonlite::fromJSON(path, simplifyVector = TRUE)
  utils::modifyList(defaults, loaded)
}

# ---------------------------------------------------------------------------
# 3. Metric-exact sans-serif font resolution (Arial / Liberation Sans)
# ---------------------------------------------------------------------------
scifig_font_family <- function(tokens = NULL) {
  tok <- tokens %||% scifig_load_tokens()
  env_fam <- Sys.getenv("SCIFIG_FONT_FAMILY", "")
  if (nzchar(env_fam)) return(env_fam)
  fam <- tok$typography$resolved_family
  if (!is.null(fam) && nzchar(fam)) return(as.character(fam))
  if (requireNamespace("systemfonts", quietly = TRUE)) {
    ns <- asNamespace("systemfonts")
    mf <- if (exists("match_fonts", envir = ns, inherits = FALSE)) {
      get("match_fonts", envir = ns)
    } else if (exists("match_font", envir = ns, inherits = FALSE)) {
      get("match_font", envir = ns)
    } else {
      NULL
    }
    if (!is.null(mf)) {
      for (cand in c("Arial", "Liberation Sans", "Helvetica", "DejaVu Sans")) {
        m <- tryCatch(mf(cand), error = function(e) NULL)
        if (!is.null(m) && length(m$path) > 0 && nzchar(m$path[1])) {
          base_nm <- tolower(basename(m$path[1]))
          if (cand == "Arial" && grepl("arial", base_nm)) return("Arial")
          if (cand == "Liberation Sans" && grepl("liberation", base_nm)) return("Liberation Sans")
        }
      }
    }
  }
  "sans"
}

scifig_svglite_fonts <- function(tokens = NULL) {
  fam <- scifig_font_family(tokens)
  list(sans = fam)
}

# ---------------------------------------------------------------------------
# 4. Semantic palette & ggplot2 scale helpers
# ---------------------------------------------------------------------------
scifig_color <- function(role, tokens = NULL) {
  tok <- tokens %||% scifig_load_tokens()
  sem <- tok$colors$semantic
  neu <- tok$colors$neutrals
  if (!is.null(sem[[role]])) return(as.character(sem[[role]]))
  if (!is.null(neu[[role]])) return(as.character(neu[[role]]))
  stop(sprintf("Unknown scifig color role: '%s'", role))
}

scifig_palette <- function(roles = NULL, tokens = NULL) {
  tok <- tokens %||% scifig_load_tokens()
  if (is.null(roles)) {
    cyc <- tok$colors$discrete_cycle
    return(as.character(unlist(cyc, use.names = FALSE)))
  }
  vals <- vapply(roles, function(r) scifig_color(r, tok), character(1))
  names(vals) <- roles
  vals
}

scale_color_scifig <- function(values = NULL, roles = NULL, tokens = NULL, ...) {
  pal <- if (!is.null(values)) values else scifig_palette(roles = roles, tokens = tokens)
  ggplot2::scale_color_manual(values = pal, ...)
}

scale_fill_scifig <- function(values = NULL, roles = NULL, tokens = NULL, ...) {
  pal <- if (!is.null(values)) values else scifig_palette(roles = roles, tokens = tokens)
  ggplot2::scale_fill_manual(values = pal, ...)
}

# ---------------------------------------------------------------------------
# 5. Cohesive editorial ggplot2 themes & consort defaults
# ---------------------------------------------------------------------------
theme_scifig <- function(
  tokens = NULL,
  base_size = NULL,
  transparent = NULL,
  grid = c("none", "y", "x", "both"),
  open_axes = TRUE
) {
  tok <- tokens %||% scifig_load_tokens()
  grid <- match.arg(grid)
  fam <- scifig_font_family(tok)
  bs <- as.numeric(base_size %||% tok$typography$base_pt %||% 7.5)
  is_trans <- if (is.null(transparent)) isTRUE(tok$export$transparent) else isTRUE(transparent)

  ink <- tok$colors$neutrals$ink %||% "#111827"
  slate_mid <- tok$colors$neutrals$slate_mid %||% "#475569"
  hairline <- tok$colors$neutrals$hairline %||% "#CBD5E1"
  grid_col <- tok$colors$neutrals$grid %||% "#F1F5F9"
  bg_el <- if (is_trans) ggplot2::element_blank() else ggplot2::element_rect(fill = "#FFFFFF", color = NA)

  axis_lwd <- scifig_lwd(tok$strokes$axis_pt %||% 0.55)
  tick_lwd <- scifig_lwd(tok$strokes$tick_pt %||% 0.50)
  grid_lwd <- scifig_lwd(tok$strokes$grid_pt %||% 0.35)
  tick_len <- grid::unit(tok$axes$tick_length_pt %||% 2.5, "pt")

  grid_x <- if (grid %in% c("x", "both")) ggplot2::element_line(color = grid_col, linewidth = grid_lwd) else ggplot2::element_blank()
  grid_y <- if (grid %in% c("y", "both")) ggplot2::element_line(color = grid_col, linewidth = grid_lwd) else ggplot2::element_blank()
  axis_line <- if (isTRUE(open_axes)) ggplot2::element_line(color = hairline, linewidth = axis_lwd) else ggplot2::element_blank()

  ggplot2::theme_minimal(base_size = bs, base_family = fam) +
    ggplot2::theme(
      plot.background = bg_el,
      panel.background = bg_el,
      panel.border = ggplot2::element_blank(),
      panel.grid.major.x = grid_x,
      panel.grid.major.y = grid_y,
      panel.grid.minor = ggplot2::element_blank(),
      axis.line = axis_line,
      axis.ticks = ggplot2::element_line(color = hairline, linewidth = tick_lwd),
      axis.ticks.length = tick_len,
      axis.title = ggplot2::element_text(
        family = fam,
        size = tok$typography$axis_title_pt %||% bs,
        color = slate_mid,
        face = "plain"
      ),
      axis.text = ggplot2::element_text(
        family = fam,
        size = tok$typography$axis_text_pt %||% (bs * 0.9),
        color = ink
      ),
      plot.title = ggplot2::element_text(
        family = fam,
        size = tok$typography$title_pt %||% (bs * 1.12),
        color = ink,
        face = "bold",
        hjust = 0,
        margin = ggplot2::margin(b = 4)
      ),
      plot.subtitle = ggplot2::element_text(
        family = fam,
        size = tok$typography$subtitle_pt %||% (bs * 0.95),
        color = slate_mid,
        hjust = 0,
        margin = ggplot2::margin(b = 4)
      ),
      legend.background = ggplot2::element_blank(),
      legend.key = ggplot2::element_blank(),
      legend.title = ggplot2::element_text(
        family = fam,
        size = tok$typography$legend_pt %||% (bs * 0.9),
        color = ink,
        face = "bold"
      ),
      legend.text = ggplot2::element_text(
        family = fam,
        size = tok$typography$legend_pt %||% (bs * 0.9),
        color = ink
      ),
      strip.background = ggplot2::element_blank(),
      strip.text = ggplot2::element_text(
        family = fam,
        size = tok$typography$axis_title_pt %||% bs,
        color = ink,
        face = "bold"
      ),
      plot.margin = ggplot2::margin(4, 4, 4, 4)
    )
}

theme_scifig_void <- function(tokens = NULL, base_size = NULL, transparent = TRUE) {
  tok <- tokens %||% scifig_load_tokens()
  fam <- scifig_font_family(tok)
  bs <- as.numeric(base_size %||% tok$typography$base_pt %||% 7.5)
  bg_el <- if (isTRUE(transparent)) ggplot2::element_blank() else ggplot2::element_rect(fill = "#FFFFFF", color = NA)
  ggplot2::theme_void(base_size = bs, base_family = fam) +
    ggplot2::theme(
      plot.background = bg_el,
      panel.background = bg_el,
      legend.background = ggplot2::element_blank(),
      legend.key = ggplot2::element_blank(),
      plot.margin = ggplot2::margin(0, 0, 0, 0)
    )
}

scifig_set_consort_defaults <- function(tokens = NULL, font_pt = NULL, pad_u = 1.8) {
  if (!requireNamespace("consort", quietly = TRUE)) {
    stop("Missing R package: consort. Install it explicitly before calling scifig_set_consort_defaults().")
  }
  tok <- tokens %||% scifig_load_tokens()
  fam <- scifig_font_family(tok)
  fpt <- as.numeric(font_pt %||% tok$typography$axis_text_pt %||% 6.8)
  ink <- tok$colors$neutrals$ink %||% "#111827"
  slate <- tok$colors$neutrals$slate_dark %||% "#1E293B"
  consort::set_consort_defaults(
    txt_gp = grid::gpar(fontfamily = fam, fontsize = fpt, col = ink),
    box_gp = grid::gpar(fill = "#FFFFFF", col = slate, lwd = tok$strokes$box_pt %||% 0.75),
    arrow_gp = grid::gpar(col = tok$colors$neutrals$slate_mid %||% "#475569", lwd = tok$strokes$axis_pt %||% 0.65),
    pad_u = pad_u,
    parse_markup = TRUE
  )
}

# ---------------------------------------------------------------------------
# 6. Pure-vector svglite normalization & safe device wrappers
# ---------------------------------------------------------------------------
scifig_normalize_svg_file <- function(
  path,
  transparent = TRUE,
  stroke_linejoin = c("miter", "round"),
  sanitize_typography = FALSE
) {
  stroke_linejoin <- match.arg(stroke_linejoin)
  raw <- paste(readLines(path, warn = FALSE, encoding = "UTF-8"), collapse = "\n")

  # 1. Normalize single-quoted attributes emitted by svglite -> double quotes.
  #    Rewrite style='...' in one pass (converting inner CSS double quotes like
  #    font-family: "Liberation Sans" to single quotes while double-quoting the
  #    attribute itself) so outer and inner quotes never collide in XML.
  m_style <- gregexpr("style='[^']*'", raw, perl = TRUE)
  regmatches(raw, m_style) <- lapply(
    regmatches(raw, m_style),
    function(xs) {
      if (length(xs) == 0L) return(xs)
      vapply(xs, function(x) {
        inner <- substr(x, 8L, nchar(x) - 1L)
        inner <- gsub("\"", "'", inner, fixed = TRUE)
        paste0("style=\"", inner, "\"")
      }, character(1), USE.NAMES = FALSE)
    }
  )
  raw <- gsub("([a-zA-Z0-9_:-]+)='([^'\"]*)'", "\\1=\"\\2\"", raw, perl = TRUE)

  # 2. Optional crisp miter joins for consort/Swiss linework
  if (stroke_linejoin == "miter") {
    raw <- gsub("stroke-linejoin:\\s*round;", "stroke-linejoin: miter;", raw, perl = TRUE)
  }

  # 3. Strip full-canvas opaque background rect when transparent = TRUE
  if (isTRUE(transparent)) {
    raw <- gsub(
      "<rect\\s+width=\"100%\"\\s+height=\"100%\"[^>]*/>",
      "",
      raw,
      perl = TRUE
    )
  }

  # 4. Explicitly declare fill: none on <polyline> elements lacking fill:
  raw <- gsub(
    "(<polyline\\b[^>]*style=\")((?:(?!fill:)[^\"])*)(\")",
    "\\1fill: none; \\2\\3",
    raw,
    perl = TRUE
  )

  # 5. Optional typography sanitizer (em-dash -> en-dash)
  if (isTRUE(sanitize_typography)) {
    raw <- gsub("\u2014", "\u2013", raw, fixed = TRUE)
  }

  writeLines(raw, con = path, useBytes = TRUE)
  invisible(path)
}

scifig_with_svg_device <- function(
  path,
  width_mm = NULL,
  height_mm = NULL,
  width_pt = NULL,
  height_pt = NULL,
  tokens = NULL,
  bg = "transparent",
  stroke_linejoin = c("miter", "round"),
  normalize = TRUE,
  expr
) {
  tok <- tokens %||% scifig_load_tokens()
  stroke_linejoin <- match.arg(stroke_linejoin)

  w_in <- if (!is.null(width_pt)) {
    scifig_pt_to_in(width_pt)
  } else if (!is.null(width_mm)) {
    scifig_mm_to_in(width_mm)
  } else {
    as.numeric(tok$geometry$width_in %||% scifig_mm_to_in(170.0))
  }

  h_in <- if (!is.null(height_pt)) {
    scifig_pt_to_in(height_pt)
  } else if (!is.null(height_mm)) {
    scifig_mm_to_in(height_mm)
  } else {
    as.numeric(tok$geometry$height_in %||% scifig_mm_to_in(110.0))
  }

  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  if ("cowplot" %in% loadedNamespaces()) {
    tryCatch(cowplot::set_null_device("cairo"), error = function(e) NULL)
  }

  used_svglite <- requireNamespace("svglite", quietly = TRUE)
  if (used_svglite) {
    svglite::svglite(
      filename = path,
      width = w_in,
      height = h_in,
      bg = bg,
      system_fonts = scifig_svglite_fonts(tok)
    )
  } else {
    warning("R package 'svglite' is not installed; falling back to grDevices::svg() (glyphs may be outlined).")
    grDevices::svg(filename = path, width = w_in, height = h_in, bg = bg)
  }

  on.exit(grDevices::dev.off(), add = TRUE)
  force(expr)
  grDevices::dev.off()
  on.exit(NULL)

  if (isTRUE(normalize) && file.exists(path)) {
    scifig_normalize_svg_file(
      path,
      transparent = identical(bg, "transparent") || identical(bg, "NA"),
      stroke_linejoin = stroke_linejoin
    )
  }
  invisible(path)
}

scifig_save_svg <- function(
  plot,
  path,
  width_mm = NULL,
  height_mm = NULL,
  width_pt = NULL,
  height_pt = NULL,
  tokens = NULL,
  bg = "transparent",
  stroke_linejoin = c("miter", "round"),
  normalize = TRUE
) {
  scifig_with_svg_device(
    path = path,
    width_mm = width_mm,
    height_mm = height_mm,
    width_pt = width_pt,
    height_pt = height_pt,
    tokens = tokens,
    bg = bg,
    stroke_linejoin = stroke_linejoin,
    normalize = normalize,
    expr = {
      if (inherits(plot, "grob") || inherits(plot, "gtable")) {
        grid::grid.newpage()
        grid::grid.draw(plot)
      } else {
        print(plot)
      }
    }
  )
}

scifig_save_multiformat <- function(
  plot,
  out_stem,
  formats = c("svg", "pdf", "png"),
  width_mm = NULL,
  height_mm = NULL,
  dpi = 300L,
  tokens = NULL,
  bg = "transparent"
) {
  tok <- tokens %||% scifig_load_tokens()
  w_in <- scifig_mm_to_in(width_mm %||% tok$geometry$width_mm %||% 170.0)
  h_in <- scifig_mm_to_in(height_mm %||% tok$geometry$height_mm %||% 110.0)
  fam <- scifig_font_family(tok)
  written <- character(0)

  draw_obj <- function() {
    if (inherits(plot, "grob") || inherits(plot, "gtable")) {
      grid::grid.newpage()
      grid::grid.draw(plot)
    } else {
      print(plot)
    }
  }

  for (fmt in tolower(formats)) {
    target <- paste0(out_stem, ".", fmt)
    dir.create(dirname(target), recursive = TRUE, showWarnings = FALSE)
    if (fmt == "svg") {
      scifig_save_svg(plot, target, width_mm = w_in * 25.4, height_mm = h_in * 25.4, tokens = tok, bg = bg)
    } else if (fmt == "pdf") {
      if (isTRUE(capabilities("cairo"))) {
        grDevices::cairo_pdf(filename = target, width = w_in, height = h_in, family = fam, bg = if (bg == "transparent") "white" else bg)
      } else {
        grDevices::pdf(file = target, width = w_in, height = h_in, useDingbats = FALSE)
      }
      draw_obj()
      grDevices::dev.off()
    } else if (fmt %in% c("png", "tif", "tiff")) {
      use_ragg <- requireNamespace("ragg", quietly = TRUE)
      bg_r <- if (bg == "transparent") "transparent" else "#FFFFFF"
      if (fmt == "png" && use_ragg) {
        ragg::agg_png(filename = target, width = w_in, height = h_in, units = "in", res = as.integer(dpi), background = bg_r)
      } else if (fmt == "png") {
        grDevices::png(filename = target, width = w_in, height = h_in, units = "in", res = as.integer(dpi), bg = bg_r)
      } else if (use_ragg) {
        ragg::agg_tiff(filename = target, width = w_in, height = h_in, units = "in", res = as.integer(dpi), background = bg_r)
      } else {
        grDevices::tiff(filename = target, width = w_in, height = h_in, units = "in", res = as.integer(dpi), bg = bg_r)
      }
      draw_obj()
      grDevices::dev.off()
    } else {
      stop(sprintf("Unsupported R export format: %s", fmt))
    }
    written <- c(written, target)
  }
  invisible(written)
}

scifig_write_anchors <- function(anchors, path, w_pt, h_pt) {
  if (!requireNamespace("jsonlite", quietly = TRUE)) {
    stop("Writing scifig anchors requires R package 'jsonlite'.")
  }
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  payload <- list(
    schema_version = 1L,
    units = "pt",
    width_pt = as.numeric(w_pt),
    height_pt = as.numeric(h_pt),
    anchors = anchors
  )
  jsonlite::write_json(payload, path = path, auto_unbox = TRUE, pretty = TRUE)
  invisible(path)
}
