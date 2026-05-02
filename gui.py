"""
gui.py  —  Nexus Travel Assistant (Sri Lanka)
All pixel-level fixes applied:
  • No airplane icon in chat bubbles — plain coloured initials avatar
  • Fonts reduced throughout
  • Bot avatar is a proper crisp circle via PIL/ImageTk (falls back to canvas anti-aliased oval)
  • Typing-indicator dots drawn with pixel-perfect canvas approach
  • Send button drawn correctly — no overflow artefacts
  • Profile: no KPI stats, no quick-action rows — just hero card + sign-out
  • "Back to chat" is a proper CTkButton, always visible at top of each view
"""

import sys, random, threading, time, math

# ── tkinter ────────────────────────────────────────────────────────────────────
try:
    import tkinter as tk
except ModuleNotFoundError:
    sys.stderr.write("ERROR: tkinter not found.\nDebian/Ubuntu: sudo apt install python3-tk\n")
    sys.exit(1)

# ── customtkinter ──────────────────────────────────────────────────────────────
try:
    import customtkinter as ctk
except ModuleNotFoundError:
    sys.stderr.write("ERROR: customtkinter not found.\npip install customtkinter\n")
    sys.exit(1)

# Optional PIL for crisp circle avatars
try:
    from PIL import Image, ImageDraw, ImageTk
    _PIL = True
except ImportError:
    _PIL = False

from handlers import auth_handler

# ══════════════════════════════════════════════════════════════════════════════
#  PALETTE  — one random pair chosen per session
# ══════════════════════════════════════════════════════════════════════════════
_PALETTES = [
    {"bot": "#2ECC71", "bot_dk": "#27AE60", "usr": "#3498DB", "usr_dk": "#2475A8"},
    {"bot": "#1ABC9C", "bot_dk": "#16A085", "usr": "#9B59B6", "usr_dk": "#7D3C98"},
    {"bot": "#27AE60", "bot_dk": "#1E8449", "usr": "#E67E22", "usr_dk": "#BA6A1A"},
    {"bot": "#00BCD4", "bot_dk": "#0097A7", "usr": "#E53935", "usr_dk": "#B71C1C"},
    {"bot": "#43A047", "bot_dk": "#388E3C", "usr": "#1565C0", "usr_dk": "#0D47A1"},
]
_P = random.choice(_PALETTES)
BOT_C  = _P["bot"];  BOT_DK  = _P["bot_dk"]
USR_C  = _P["usr"];  USR_DK  = _P["usr_dk"]

# ══════════════════════════════════════════════════════════════════════════════
#  DESIGN TOKENS
# ══════════════════════════════════════════════════════════════════════════════
BG_BASE   = "#0D1117"
BG_SURF   = "#161B22"
BG_CARD   = "#1C2333"
BG_INPUT  = "#21262D"
T_PRI     = "#E6EDF3"
T_SEC     = "#8B949E"
T_MUTED   = "#3D444D"

# Fonts — deliberately small/compact
F_HEAD  = ("Segoe UI", 13, "bold")
F_BODY  = ("Segoe UI", 11)
F_SMALL = ("Segoe UI", 10)
F_TINY  = ("Segoe UI", 9)
F_MONO  = ("Consolas", 10)

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


# ══════════════════════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════════════════════
def _hex_to_rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

def _blend(c1, c2, t):
    """Linear blend: t=1 → c1, t=0 → c2"""
    r1,g1,b1 = _hex_to_rgb(c1); r2,g2,b2 = _hex_to_rgb(c2)
    r=int(r1*t+r2*(1-t)); g=int(g1*t+g2*(1-t)); b=int(b1*t+b2*(1-t))
    return f"#{r:02x}{g:02x}{b:02x}"

def _darken(h, f=0.82):
    r,g,b = _hex_to_rgb(h)
    return f"#{int(r*f):02x}{int(g*f):02x}{int(b*f):02x}"


def _make_circle_image(size, fill_hex, text="", text_size=14):
    """Return a PIL ImageTk of a crisp filled circle (requires PIL)."""
    img = Image.new("RGBA", (size, size), (0,0,0,0))
    d   = ImageDraw.Draw(img)
    d.ellipse([0,0,size-1,size-1], fill=(*_hex_to_rgb(fill_hex), 255))
    if text:
        try:
            from PIL import ImageFont
            fnt = ImageFont.truetype("segoeui.ttf", text_size)
        except Exception:
            fnt = None
        bbox = d.textbbox((0,0), text, font=fnt) if fnt else d.textbbox((0,0), text)
        tw = bbox[2]-bbox[0]; th = bbox[3]-bbox[1]
        d.text(((size-tw)//2, (size-th)//2 - 1), text, fill=(255,255,255,255), font=fnt)
    return ImageTk.PhotoImage(img)


def _draw_crisp_circle(canvas, cx, cy, r, fill, outline=None, width=0, tag=None):
    """
    Draw a circle on a tk.Canvas using many polygon points so it looks
    crisp even without PIL.  Returns the canvas item id.
    """
    pts = []
    steps = max(48, r * 4)
    for i in range(steps):
        angle = 2 * math.pi * i / steps
        pts.append(cx + r * math.cos(angle))
        pts.append(cy + r * math.sin(angle))
    kw = dict(fill=fill, outline=outline or fill, width=width, smooth=True)
    if tag:
        kw["tags"] = tag
    return canvas.create_polygon(pts, **kw)


def _back_button(parent, command):
    """A consistent, always-visible back-to-chat button."""
    return ctk.CTkButton(
        parent,
        text="← Back to chat",
        command=command,
        width=120, height=28,
        corner_radius=14,
        font=F_SMALL,
        fg_color=BG_INPUT,
        hover_color=BG_CARD,
        text_color=T_SEC,
        border_width=1,
        border_color=T_MUTED,
    )


def _form_field(parent, placeholder, show=None, icon=""):
    """Icon + entry inside a rounded frame."""
    frame = ctk.CTkFrame(parent, fg_color=BG_INPUT, corner_radius=10, height=42)
    frame.pack(fill="x", pady=5)
    frame.pack_propagate(False)
    if icon:
        ctk.CTkLabel(frame, text=icon, font=("Segoe UI", 13),
                     text_color=T_SEC, fg_color=BG_INPUT, width=32).pack(side="left", padx=(10,0))
    entry = ctk.CTkEntry(
        frame,
        placeholder_text=placeholder,
        placeholder_text_color=T_MUTED,
        text_color=T_PRI,
        font=F_BODY,
        fg_color=BG_INPUT,
        border_width=0,
        show=show or "",
    )
    entry.pack(side="left", fill="both", expand=True, padx=(6,10))
    return entry


def _primary_btn(parent, text, command, color=None, height=40):
    color = color or BOT_C
    return ctk.CTkButton(
        parent, text=text, command=command,
        height=height, corner_radius=20,
        font=("Segoe UI", 11, "bold"),
        fg_color=color, hover_color=_darken(color),
        text_color="#FFFFFF",
    )


def _link_label(parent, text, command):
    lbl = ctk.CTkLabel(parent, text=text, font=F_SMALL,
                        text_color=BOT_C, cursor="hand2")
    lbl.bind("<Button-1>", lambda _: command())
    return lbl


# ══════════════════════════════════════════════════════════════════════════════
#  BUBBLE CANVAS
# ══════════════════════════════════════════════════════════════════════════════
class BubbleCanvas(tk.Canvas):
    """
    Renders chat bubbles on a plain tk.Canvas for full pixel control.
    Bot  → left side, coloured initials avatar (no airplane)
    User → right side, no avatar
    """

    PAD_X   = 12
    PAD_Y   = 8
    AVT_R   = 14          # avatar radius in pixels
    MAX_W   = 0.70        # max bubble width as fraction of canvas width
    GAP     = 10          # vertical gap between bubbles

    def __init__(self, master, **kw):
        super().__init__(master, bg=BG_BASE, bd=0, highlightthickness=0, **kw)
        self._y      = 12   # draw cursor
        self._typing_tag = None
        self._typing_y   = 0
        self._typing_bh  = 0

        self.bind("<MouseWheel>", self._scroll)
        self.bind("<Button-4>",   self._scroll)
        self.bind("<Button-5>",   self._scroll)

    # ── scroll ────────────────────────────────────────────────────────────────
    def _scroll(self, e):
        if e.num == 4:   self.yview_scroll(-1, "units")
        elif e.num == 5: self.yview_scroll( 1, "units")
        else:            self.yview_scroll(int(-1*(e.delta/120)), "units")

    # ── internal helpers ──────────────────────────────────────────────────────
    def _canvas_w(self):
        return max(self.winfo_width(), 360)

    def _measure(self, text, max_w):
        """Return (text_w, text_h) for `text` wrapped at max_w."""
        tid = self.create_text(0, -9999, text=text, font=F_BODY,
                               width=max_w, anchor="nw")
        bb  = self.bbox(tid)
        self.delete(tid)
        if not bb:
            return 0, 0
        return bb[2]-bb[0], bb[3]-bb[1]

    def _pill(self, x, y, w, h, fill, tag=None):
        """Rounded rectangle bubble using a smooth polygon."""
        r  = min(14, h//2)
        pts = [
            x+r,   y,      x+w-r, y,
            x+w,   y,      x+w,   y+r,
            x+w,   y+h-r,  x+w,   y+h,
            x+w-r, y+h,    x+r,   y+h,
            x,     y+h,    x,     y+h-r,
            x,     y+r,    x,     y,
        ]
        kw = dict(fill=fill, outline=fill, width=0, smooth=True)
        if tag: kw["tags"] = tag
        self.create_polygon(pts, **kw)

    def _update_scroll(self):
        cw = self._canvas_w()
        self.configure(scrollregion=(0, 0, cw, self._y + 20))
        self.yview_moveto(1.0)

    # ── public API ────────────────────────────────────────────────────────────
    def add_bubble(self, text: str, sender: str = "bot"):
        cw       = self._canvas_w()
        max_tw   = int(cw * self.MAX_W) - self.PAD_X * 2
        tw, th   = self._measure(text, max_tw)
        if tw == 0 and th == 0:
            return
        bw = tw + self.PAD_X * 2
        bh = th + self.PAD_Y * 2
        margin   = 10
        avt_diam = self.AVT_R * 2

        # ── SYSTEM ────────────────────────────────────────────────────────────
        if sender == "system":
            tw2, th2 = self._measure(text, int(cw * 0.80) - self.PAD_X * 2)
            bw2 = tw2 + self.PAD_X * 2
            bh2 = th2 + self.PAD_Y * 2
            x0 = (cw - bw2) // 2
            self._pill(x0, self._y, bw2, bh2, "#252D3A")
            self.create_text(x0 + self.PAD_X, self._y + self.PAD_Y,
                             text=text, font=F_TINY, fill=T_SEC,
                             width=int(cw*0.80)-self.PAD_X*2, anchor="nw")
            self._y += bh2 + self.GAP

        # ── USER ──────────────────────────────────────────────────────────────
        elif sender == "user":
            x0 = cw - margin - bw
            x0 = max(x0, margin + avt_diam + 6)
            self._pill(x0, self._y, bw, bh, USR_C)
            self.create_text(x0 + self.PAD_X, self._y + self.PAD_Y,
                             text=text, font=F_BODY, fill="#FFFFFF",
                             width=max_tw, anchor="nw")
            self._y += bh + self.GAP

        # ── BOT ───────────────────────────────────────────────────────────────
        else:
            # Avatar: crisp circle with user initial "N" (Nexus)
            ax = margin + self.AVT_R
            ay = self._y + max(bh // 2, self.AVT_R)

            _draw_crisp_circle(self, ax, ay, self.AVT_R, fill=BOT_C)
            # "N" for Nexus
            self.create_text(ax, ay, text="N", font=("Segoe UI", 9, "bold"),
                             fill="#FFFFFF")

            bx = margin + avt_diam + 6
            self._pill(bx, self._y, bw, bh, BG_CARD)
            # thin left accent line
            self.create_rectangle(bx, self._y + 5, bx + 2, self._y + bh - 5,
                                  fill=BOT_C, outline="")
            self.create_text(bx + self.PAD_X + 2, self._y + self.PAD_Y,
                             text=text, font=F_BODY, fill=T_PRI,
                             width=max_tw - 2, anchor="nw")
            self._y += bh + self.GAP

        self._update_scroll()

    # ── TYPING INDICATOR ──────────────────────────────────────────────────────
    def add_typing_indicator(self):
        tag = f"__typing_{id(self)}__"
        cw  = self._canvas_w()
        margin   = 10
        avt_diam = self.AVT_R * 2

        # Avatar
        ax = margin + self.AVT_R
        bh = 34
        ay = self._y + bh // 2

        _draw_crisp_circle(self, ax, ay, self.AVT_R, fill=BOT_C, tag=tag)
        self.create_text(ax, ay, text="N", font=("Segoe UI", 9, "bold"),
                         fill="#FFFFFF", tags=tag)

        bx = margin + avt_diam + 6
        bw = 62
        self._pill_tag(bx, self._y, bw, bh, BG_CARD, tag)

        # Three dots — fixed size, perfectly centred in the pill
        dot_r   = 4
        dot_gap = 13
        base_x  = bx + bw // 2 - dot_gap
        base_y  = self._y + bh // 2

        self._dot_ids = []
        for i in range(3):
            dx = base_x + i * dot_gap
            oid = self.create_oval(
                dx - dot_r, base_y - dot_r,
                dx + dot_r, base_y + dot_r,
                fill=BOT_C, outline="", tags=tag
            )
            self._dot_ids.append(oid)

        self._typing_tag = tag
        self._typing_y   = self._y
        self._typing_bh  = bh
        self._y         += bh + self.GAP
        self._update_scroll()
        self._animate_dots(0)
        return tag

    def _pill_tag(self, x, y, w, h, fill, tag):
        r   = min(12, h // 2)
        pts = [
            x+r,   y,    x+w-r, y,
            x+w,   y,    x+w,   y+r,
            x+w,   y+h-r,x+w,   y+h,
            x+w-r, y+h,  x+r,   y+h,
            x,     y+h,  x,     y+h-r,
            x,     y+r,  x,     y,
        ]
        self.create_polygon(pts, fill=fill, outline=fill, width=0,
                            smooth=True, tags=tag)

    def _animate_dots(self, frame):
        if not self.winfo_exists():
            return
        if not self._typing_tag:
            return
        items = self.find_withtag(self._typing_tag)
        if not items:
            return
        for i, oid in enumerate(self._dot_ids):
            lit = (frame % 4) == i        # each dot lights in sequence, 4th frame = pause
            clr = BOT_C if lit else _blend(BOT_C, BG_CARD, 0.25)
            try:
                self.itemconfigure(oid, fill=clr)
            except tk.TclError:
                return
        self.after(320, lambda: self._animate_dots(frame + 1))

    def remove_typing_indicator(self, tag):
        self.delete(tag)
        self._y         = self._typing_y
        self._typing_tag = None
        cw = self._canvas_w()
        self.configure(scrollregion=(0, 0, cw, self._y + 20))


# ══════════════════════════════════════════════════════════════════════════════
#  SEND BUTTON — drawn on a tk.Canvas, pixel-perfect
# ══════════════════════════════════════════════════════════════════════════════
class SendButton(tk.Canvas):
    SZ = 40   # canvas + button size

    def __init__(self, master, command, **kw):
        super().__init__(master, width=self.SZ, height=self.SZ,
                         bg=BG_SURF, bd=0, highlightthickness=0,
                         cursor="hand2", **kw)
        self._cmd     = command
        self._hovered = False
        self._draw()
        self.bind("<Enter>",    self._enter)
        self.bind("<Leave>",    self._leave)
        self.bind("<Button-1>", self._click)

    def _enter(self, _): self._hovered = True;  self._draw()
    def _leave(self, _): self._hovered = False; self._draw()
    def _click(self, _): self._cmd()

    def _draw(self):
        self.delete("all")
        sz  = self.SZ
        r   = sz // 2 - 1            # circle radius
        cx  = cy = sz // 2

        # crisp filled circle
        clr = USR_DK if self._hovered else USR_C
        _draw_crisp_circle(self, cx, cy, r, fill=clr)

        # Arrow: right-pointing solid triangle, inset from circle
        # tip at 72% right, tail at 30% left, vertically centred
        tx   = int(cx + r * 0.46)
        tail = int(cx - r * 0.25)
        half = int(r * 0.38)
        pts  = [tx, cy,   tail, cy - half,   tail, cy + half]
        self.create_polygon(pts, fill="#FFFFFF", outline="", smooth=False)


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN APP WINDOW
# ══════════════════════════════════════════════════════════════════════════════
class NexusApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Nexus — Sri Lanka Travel Assistant")
        self.geometry("500x760")
        self.minsize(400, 580)
        self.configure(fg_color=BG_BASE)

        self.current_user = None

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, height=54, corner_radius=0, fg_color=BG_SURF)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_propagate(False)
        hdr.grid_columnconfigure(1, weight=1)
        self._hdr = hdr

        self._auth_btn_slot = ctk.CTkFrame(hdr, fg_color="transparent", width=110)
        self._auth_btn_slot.grid(row=0, column=0, padx=12, pady=10, sticky="w")
        self._auth_btn_slot.grid_propagate(False)
        self._auth_widget = None
        self._rebuild_auth_btn()

        # Brand centre
        brand = ctk.CTkFrame(hdr, fg_color="transparent")
        brand.grid(row=0, column=1)
        ctk.CTkLabel(brand, text="NEXUS", font=("Segoe UI", 14, "bold"),
                     text_color=T_PRI).pack(side="left")
        ctk.CTkLabel(brand, text="  Sri Lanka", font=("Segoe UI", 10),
                     text_color=BOT_C).pack(side="left", pady=(3,0))

        # Live dot right
        ctk.CTkLabel(hdr, text="● online", font=("Segoe UI", 9, "bold"),
                     text_color=BOT_C).grid(row=0, column=2, padx=14)

        # ── Content area ──────────────────────────────────────────────────────
        self._content = ctk.CTkFrame(self, fg_color="transparent")
        self._content.grid(row=1, column=0, sticky="nsew")
        self._content.grid_rowconfigure(0, weight=1)
        self._content.grid_columnconfigure(0, weight=1)

        self.chat_view     = ChatView(self._content, self)
        self.login_view    = LoginView(self._content, self)
        self.register_view = RegisterView(self._content, self)
        self.profile_view  = ProfileView(self._content, self)

        self.show_chat()

    # ── Navigation ────────────────────────────────────────────────────────────
    def _hide_all(self):
        for v in (self.chat_view, self.login_view,
                  self.register_view, self.profile_view):
            v.grid_forget()

    def show_chat(self):
        self._hide_all()
        self.chat_view.grid(row=0, column=0, sticky="nsew")

    def show_login(self):
        self._hide_all()
        self.login_view.grid(row=0, column=0, sticky="nsew")

    def show_register(self):
        self._hide_all()
        self.register_view.grid(row=0, column=0, sticky="nsew")

    def show_profile(self):
        self._hide_all()
        self.profile_view.refresh()
        self.profile_view.grid(row=0, column=0, sticky="nsew")

    # ── Auth helpers ──────────────────────────────────────────────────────────
    def _rebuild_auth_btn(self):
        if self._auth_widget:
            self._auth_widget.destroy()
        if self.current_user:
            initial = self.current_user["name"][0].upper()
            self._auth_widget = ctk.CTkButton(
                self._auth_btn_slot, text=initial,
                width=32, height=32, corner_radius=16,
                font=("Segoe UI", 12, "bold"),
                fg_color=USR_C, hover_color=USR_DK,
                command=self.show_profile,
            )
        else:
            self._auth_widget = ctk.CTkButton(
                self._auth_btn_slot, text="Sign In",
                width=74, height=30, corner_radius=15,
                font=("Segoe UI", 10, "bold"),
                fg_color=BOT_C, hover_color=BOT_DK,
                command=self.show_login,
            )
        self._auth_widget.pack(side="left")

    def login_success(self, user_data):
        self.current_user = user_data
        self._rebuild_auth_btn()
        self.show_chat()
        name = user_data["name"].split()[0]
        self.chat_view.push_system(f"Welcome back, {name}! How can I help plan your Sri Lanka trip?")

    def logout(self):
        self.current_user = None
        self._rebuild_auth_btn()
        self.show_chat()
        self.chat_view.push_system("You've been signed out. Browse freely or sign in to book.")

    # legacy compat
    def update_header(self): self._rebuild_auth_btn()
    def insert_message(self, sender, msg, **_): self.chat_view.push_system(msg)


# ══════════════════════════════════════════════════════════════════════════════
#  CHAT VIEW
# ══════════════════════════════════════════════════════════════════════════════
class ChatView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=BG_BASE, corner_radius=0)
        self.app = app
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # ── Bubble area ───────────────────────────────────────────────────────
        bubble_wrap = ctk.CTkFrame(self, fg_color=BG_BASE, corner_radius=0)
        bubble_wrap.grid(row=0, column=0, sticky="nsew")
        bubble_wrap.grid_rowconfigure(0, weight=1)
        bubble_wrap.grid_columnconfigure(0, weight=1)

        self.canvas = BubbleCanvas(bubble_wrap)
        self.canvas.grid(row=0, column=0, sticky="nsew")

        vsb = ctk.CTkScrollbar(bubble_wrap, command=self.canvas.yview,
                                button_color=BOT_C, button_hover_color=BOT_DK,
                                width=6)
        vsb.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=vsb.set)

        # ── Divider ───────────────────────────────────────────────────────────
        ctk.CTkFrame(self, height=1, fg_color=T_MUTED,
                     corner_radius=0).grid(row=1, column=0, sticky="ew")

        # ── Input bar ─────────────────────────────────────────────────────────
        bar = ctk.CTkFrame(self, fg_color=BG_SURF, corner_radius=0, height=60)
        bar.grid(row=2, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(
            bar, height=38, corner_radius=19,
            placeholder_text="Ask about Sri Lanka tours, destinations, bookings…",
            placeholder_text_color=T_MUTED,
            font=F_BODY,
            fg_color=BG_INPUT,
            border_color=T_MUTED, border_width=1,
            text_color=T_PRI,
        )
        self.entry.grid(row=0, column=0, padx=(12, 8), pady=11, sticky="ew")
        self.entry.bind("<Return>", lambda _: self._send())

        self._send_btn = SendButton(bar, command=self._send)
        self._send_btn.grid(row=0, column=1, padx=(0, 12), pady=11)

        # Greeting
        self.push_bot(
            "Hello! I'm Nexus, your Sri Lanka travel assistant.\n\n"
            "I can help you discover local tours, plan your itinerary, "
            "and handle bookings. Sign in to unlock full booking access, "
            "or explore as a guest!"
        )

    # ── Message API ───────────────────────────────────────────────────────────
    def push_bot(self, text):    self.canvas.add_bubble(text, "bot")
    def push_user(self, text):   self.canvas.add_bubble(text, "user")
    def push_system(self, text): self.canvas.add_bubble(text, "system")

    # legacy
    def insert_message(self, sender, message, is_system=False):
        if is_system or sender == "Nexus":
            self.push_bot(message)
        else:
            self.push_user(message)

    # ── Send ──────────────────────────────────────────────────────────────────
    def _send(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.push_user(text)
        self.entry.delete(0, "end")

        tag = self.canvas.add_typing_indicator()

        def worker():
            time.sleep(0.5)
            try:
                from controller import get_bot_response
                token = self.app.current_user["token"] if self.app.current_user else None
                reply = get_bot_response(text, token=token)
            except Exception as exc:
                reply = (
                    "⚠ Bot backend unavailable.\n"
                    "Run:  pip install -r requirements.txt\n"
                    f"({type(exc).__name__}: {exc})"
                )
            self.after(0, lambda: self._deliver(tag, reply))

        threading.Thread(target=worker, daemon=True).start()

    def _deliver(self, tag, reply):
        self.canvas.remove_typing_indicator(tag)
        self.push_bot(reply)


# ══════════════════════════════════════════════════════════════════════════════
#  LOGIN VIEW
# ══════════════════════════════════════════════════════════════════════════════
class LoginView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=BG_BASE, corner_radius=0)
        self.app = app
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        outer = ctk.CTkScrollableFrame(self, fg_color=BG_BASE,
                                        scrollbar_button_color=BG_CARD)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.grid_columnconfigure(0, weight=1)

        # Back button — row 0, always on top
        back = _back_button(outer, self.app.show_chat)
        back.grid(row=0, column=0, padx=20, pady=(16, 0), sticky="w")

        # Card — row 1
        card = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=16)
        card.grid(row=1, column=0, padx=28, pady=(16, 36), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        # colour accent stripe at top of card
        stripe = ctk.CTkFrame(card, height=3, fg_color=USR_C, corner_radius=0)
        stripe.grid(row=0, column=0, sticky="ew")

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.grid(row=1, column=0, padx=24, pady=(20, 26), sticky="ew")
        inner.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(inner, text="Welcome Back",
                     font=("Segoe UI", 16, "bold"), text_color=T_PRI).pack()
        ctk.CTkLabel(inner, text="Sign in to manage your tours & bookings",
                     font=F_SMALL, text_color=T_SEC).pack(pady=(2, 16))

        self._err = ctk.CTkLabel(inner, text="", font=F_SMALL, text_color="#FF6B6B")
        self._err.pack()

        self._email = _form_field(inner, "Email address", icon="📧")
        self._pass  = _form_field(inner, "Password",      show="*", icon="🔒")

        btn = _primary_btn(inner, "Sign In →", self._attempt, color=USR_C)
        btn.pack(fill="x", pady=(14, 6))

        ctk.CTkFrame(inner, height=1, fg_color=T_MUTED).pack(fill="x", pady=8)

        ctk.CTkLabel(inner, text="No account yet?",
                     font=F_SMALL, text_color=T_SEC).pack(pady=(4, 2))
        _link_label(inner, "Create a free account →", self.app.show_register).pack()

    def _attempt(self):
        ok, resp = auth_handler.login_user(self._email.get().strip(), self._pass.get())
        if ok:
            self._err.configure(text="")
            self._email.delete(0, "end"); self._pass.delete(0, "end")
            self.app.login_success(resp)
        else:
            self._err.configure(text=f"⚠  {resp}")


# ══════════════════════════════════════════════════════════════════════════════
#  REGISTER VIEW
# ══════════════════════════════════════════════════════════════════════════════
class RegisterView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=BG_BASE, corner_radius=0)
        self.app = app
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        outer = ctk.CTkScrollableFrame(self, fg_color=BG_BASE,
                                        scrollbar_button_color=BG_CARD)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.grid_columnconfigure(0, weight=1)

        back = _back_button(outer, self.app.show_chat)
        back.grid(row=0, column=0, padx=20, pady=(16, 0), sticky="w")

        card = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=16)
        card.grid(row=1, column=0, padx=28, pady=(16, 36), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        stripe = ctk.CTkFrame(card, height=3, fg_color=BOT_C, corner_radius=0)
        stripe.grid(row=0, column=0, sticky="ew")

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.grid(row=1, column=0, padx=24, pady=(20, 26), sticky="ew")
        inner.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(inner, text="Create Account",
                     font=("Segoe UI", 16, "bold"), text_color=T_PRI).pack()
        ctk.CTkLabel(inner, text="Join Nexus and start exploring Sri Lanka",
                     font=F_SMALL, text_color=T_SEC).pack(pady=(2, 16))

        self._err = ctk.CTkLabel(inner, text="", font=F_SMALL, text_color="#FF6B6B")
        self._err.pack()

        self._fname = _form_field(inner, "First name",    icon="👤")
        self._lname = _form_field(inner, "Last name",     icon="👤")
        self._email = _form_field(inner, "Email address", icon="📧")
        self._pass  = _form_field(inner, "Password",      show="*", icon="🔒")

        btn = _primary_btn(inner, "Create Account →", self._attempt, color=BOT_C)
        btn.pack(fill="x", pady=(14, 6))

        ctk.CTkFrame(inner, height=1, fg_color=T_MUTED).pack(fill="x", pady=8)

        ctk.CTkLabel(inner, text="Already have an account?",
                     font=F_SMALL, text_color=T_SEC).pack(pady=(4, 2))
        _link_label(inner, "Sign in here →", self.app.show_login).pack()

    def _attempt(self):
        fn = self._fname.get().strip(); ln = self._lname.get().strip()
        em = self._email.get().strip(); pw = self._pass.get()
        if not all([fn, ln, em, pw]):
            self._err.configure(text="⚠  Please fill in all fields.", text_color="#FF6B6B")
            return
        ok, msg = auth_handler.register_user(fn, ln, em, pw)
        if ok:
            self._err.configure(text="✓  Account created! Redirecting…", text_color=BOT_C)
            for e in (self._fname, self._lname, self._email, self._pass):
                e.delete(0, "end")
            self.app.after(1400, self.app.show_login)
        else:
            self._err.configure(text=f"⚠  {msg}", text_color="#FF6B6B")


# ══════════════════════════════════════════════════════════════════════════════
#  PROFILE VIEW  — hero card + sign-out only, no KPI / no quick actions
# ══════════════════════════════════════════════════════════════════════════════
class ProfileView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=BG_BASE, corner_radius=0)
        self.app = app
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        outer = ctk.CTkScrollableFrame(self, fg_color=BG_BASE,
                                        scrollbar_button_color=BG_CARD)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.grid_columnconfigure(0, weight=1)

        # Back button — always row 0
        back = _back_button(outer, self.app.show_chat)
        back.grid(row=0, column=0, padx=20, pady=(16, 0), sticky="w")

        # ── Hero card ─────────────────────────────────────────────────────────
        hero = ctk.CTkFrame(outer, fg_color=BG_CARD, corner_radius=16)
        hero.grid(row=1, column=0, padx=28, pady=(16, 12), sticky="ew")
        hero.grid_columnconfigure(0, weight=1)

        # coloured top band
        band = ctk.CTkFrame(hero, height=70, corner_radius=0, fg_color=USR_C)
        band.grid(row=0, column=0, sticky="ew")
        band.grid_propagate(False)

        # Avatar canvas — crisp circle, sits below the band
        AV = 64   # diameter
        av_c = tk.Canvas(hero, width=AV, height=AV,
                         bd=0, highlightthickness=0, bg=BG_CARD)
        av_c.grid(row=1, column=0, pady=(0, 4))
        _draw_crisp_circle(av_c, AV//2, AV//2, AV//2 - 2, fill=USR_C)
        # white ring
        _draw_crisp_circle(av_c, AV//2, AV//2, AV//2 - 2, fill="",
                           outline=BG_CARD, width=3)
        self._av_letter = av_c.create_text(AV//2, AV//2, text="?",
                                            font=("Segoe UI", 22, "bold"),
                                            fill="#FFFFFF")
        self._av_canvas = av_c

        self._name_lbl  = ctk.CTkLabel(hero, text="—",
                                        font=("Segoe UI", 14, "bold"),
                                        text_color=T_PRI)
        self._name_lbl.grid(row=2, column=0, pady=(2, 0))

        self._email_lbl = ctk.CTkLabel(hero, text="—", font=F_SMALL,
                                        text_color=T_SEC)
        self._email_lbl.grid(row=3, column=0, pady=(2, 20))

        # ── Sign-out button ───────────────────────────────────────────────────
        sign_out_wrap = ctk.CTkFrame(outer, fg_color="transparent")
        sign_out_wrap.grid(row=2, column=0, padx=28, pady=(8, 36), sticky="ew")
        sign_out_wrap.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            sign_out_wrap, text="Sign Out",
            height=40, corner_radius=20,
            font=("Segoe UI", 11, "bold"),
            fg_color="#7f1d1d", hover_color="#991b1b",
            command=self.app.logout,
        ).grid(sticky="ew")

    def refresh(self):
        u = self.app.current_user
        if u:
            self._name_lbl.configure(text=u["name"])
            self._email_lbl.configure(text=u["email"])
            self._av_canvas.itemconfigure(self._av_letter,
                                          text=u["name"][0].upper())

    # legacy compat
    def update_details(self): self.refresh()


# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = NexusApp()
    app.mainloop()