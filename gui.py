import sys

# Ensure system tkinter is available (on many Linux systems this is a separate package)
try:
    import tkinter as _tk  # noqa: F401 - used only to verify availability
except ModuleNotFoundError:
    sys.stderr.write(
        "\nERROR: The Python 'tkinter' module is not installed or not available in this environment.\n"
        "On Debian/Ubuntu: sudo apt install python3-tk\n"
        "On Fedora: sudo dnf install python3-tkinter\n"
        "On Arch: sudo pacman -S tk\n"
        "If you're using a virtualenv, ensure the system tkinter is available to that Python.\n"
    )
    sys.exit(1)

try:
    import customtkinter as ctk
except ModuleNotFoundError:
    sys.stderr.write(
        "\nERROR: The Python package 'customtkinter' is not installed in this environment.\n"
        "Install it with: pip install customtkinter\n"
    )
    sys.exit(1)

from handlers import auth_handler

# Set modern UI themes
ctk.set_appearance_mode("Dark")  # Options: "System", "Dark", "Light"
ctk.set_default_color_theme("blue")

class NexusApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Nexus - Werdora Travel Assistant")
        self.geometry("500x750")
        self.minsize(400, 600)

        # Session State
        self.current_user = None  # Will hold a dict: {"token": "...", "name": "...", "email": "..."}

        # --- Main Layout ---
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # 1. Header Navigation Bar
        self.header_frame = ctk.CTkFrame(self, height=60, corner_radius=0, fg_color=("gray85", "gray15"))
        self.header_frame.grid(row=0, column=0, sticky="ew")
        self.header_frame.grid_propagate(False)

        # App Title (Right side)
        self.title_lbl = ctk.CTkLabel(self.header_frame, text="🌴 Nexus", font=("Segoe UI", 20, "bold"))
        self.title_lbl.pack(side="right", padx=20, pady=15)

        # Dynamic Auth Button (Left side)
        self.auth_btn = ctk.CTkButton(self.header_frame, text="Sign In", width=80, height=32, command=self.show_login)
        self.auth_btn.pack(side="left", padx=20, pady=14)

        # 2. Main Content Container
        self.content_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.content_frame.grid(row=1, column=0, sticky="nsew")

        # Initialize Views
        self.chat_view = ChatView(self.content_frame, self)
        self.login_view = LoginView(self.content_frame, self)
        self.register_view = RegisterView(self.content_frame, self)
        self.profile_view = ProfileView(self.content_frame, self)

        # Show Chat by default
        self.show_chat()

    # --- Navigation Methods ---
    def hide_all_views(self):
        for view in (self.chat_view, self.login_view, self.register_view, self.profile_view):
            view.pack_forget()

    def show_chat(self):
        self.hide_all_views()
        self.chat_view.pack(fill="both", expand=True)

    def show_login(self):
        self.hide_all_views()
        self.login_view.pack(fill="both", expand=True)

    def show_register(self):
        self.hide_all_views()
        self.register_view.pack(fill="both", expand=True)

    def show_profile(self):
        self.hide_all_views()
        self.profile_view.update_details()
        self.profile_view.pack(fill="both", expand=True)

    # --- State Management Methods ---
    def update_header(self):
        """Updates the top-left button based on login state."""
        self.auth_btn.pack_forget() # Remove old button
        
        if self.current_user:
            # Create a circular profile icon button
            initial = self.current_user["name"][0].upper()
            self.auth_btn = ctk.CTkButton(
                self.header_frame, 
                text=initial, 
                width=36, height=36, 
                corner_radius=18, # Half of width makes it a perfect circle
                font=("Segoe UI", 16, "bold"),
                command=self.show_profile
            )
        else:
            # Revert to Sign In button
            self.auth_btn = ctk.CTkButton(
                self.header_frame, 
                text="Sign In", 
                width=80, height=32, 
                command=self.show_login
            )
        self.auth_btn.pack(side="left", padx=20, pady=12)

    def login_success(self, user_data):
        """Called by the Auth views when login/register succeeds."""
        self.current_user = user_data
        self.update_header()
        self.show_chat()
        self.chat_view.insert_message("Nexus", f"Welcome back, {user_data['name'].split()[0]}! How can I help you today?", is_system=True)

    def logout(self):
        self.current_user = None
        self.update_header()
        self.show_chat()
        self.chat_view.insert_message("Nexus", "You have been logged out.", is_system=True)


# ==========================================
# VIEW COMPONENTS (The Screens)
# ==========================================

class ChatView(ctk.CTkFrame):
    def __init__(self, master, app_controller):
        super().__init__(master, fg_color="transparent")
        self.app = app_controller

        # Chat display
        self.chat_display = ctk.CTkTextbox(self, state="disabled", font=("Segoe UI", 14), wrap="word")
        self.chat_display.pack(fill="both", expand=True, padx=20, pady=(20, 10))

        # Input Area
        self.input_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.input_frame.pack(fill="x", padx=20, pady=(0, 20))

        self.user_input = ctk.CTkEntry(self.input_frame, height=45, placeholder_text="Ask me about Sri Lanka tours...", font=("Segoe UI", 14))
        self.user_input.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.user_input.bind('<Return>', lambda event: self.send_message())

        self.send_btn = ctk.CTkButton(self.input_frame, text="Send", width=90, height=45, font=("Segoe UI", 14, "bold"), command=self.send_message)
        self.send_btn.pack(side="right")

        self.insert_message("Nexus", "Hello! I am Nexus. Feel free to browse as a guest, or Sign In to book a tour.")

    def insert_message(self, sender, message, is_system=False):
        self.chat_display.configure(state="normal")
        if is_system:
            self.chat_display.insert("end", f"🤖 {message}\n\n")
        else:
            icon = "👤" if sender == "You" else "🌴"
            self.chat_display.insert("end", f"{icon} {sender}: {message}\n\n")
        self.chat_display.configure(state="disabled")
        self.chat_display.yview("end")

    def send_message(self):
        user_text = self.user_input.get().strip()
        if not user_text:
            return

        self.insert_message("You", user_text)
        self.user_input.delete(0, "end")

        # Lazy-import the backend function so the GUI can start even if heavy
        # dependencies (nltk/torch) are not installed. If import fails, show a
        # friendly message asking the user to install requirements.
        try:
            from controller import get_bot_response  # local import
        except Exception as exc:  # broad on purpose to catch missing deps
            err_msg = (
                "Bot backend unavailable. Ensure project requirements are installed:\n"
                "  pip install -r requirements.txt\n"
                "If you installed requirements inside a virtualenv, activate it before running the GUI.\n"
                f"(debug: {type(exc).__name__}: {exc})"
            )
            self.insert_message("Nexus", err_msg, is_system=True)
            return

        token = self.app.current_user["token"] if self.app.current_user else None
        bot_reply = get_bot_response(user_text, token=token)
        self.insert_message("Nexus", bot_reply)


class LoginView(ctk.CTkFrame):
    def __init__(self, master, app_controller):
        super().__init__(master, fg_color="transparent")
        self.app = app_controller

        # Centered Card
        self.card = ctk.CTkFrame(self, width=350, corner_radius=15)
        self.card.place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(self.card, text="Welcome Back", font=("Segoe UI", 24, "bold")).pack(pady=(30, 20))

        self.error_lbl = ctk.CTkLabel(self.card, text="", text_color="red", font=("Segoe UI", 12))
        self.error_lbl.pack()

        self.email_entry = ctk.CTkEntry(self.card, width=280, height=40, placeholder_text="Email Address")
        self.email_entry.pack(pady=10)

        self.pass_entry = ctk.CTkEntry(self.card, width=280, height=40, placeholder_text="Password", show="*")
        self.pass_entry.pack(pady=10)

        self.login_btn = ctk.CTkButton(self.card, text="Login", width=280, height=40, command=self.attempt_login)
        self.login_btn.pack(pady=20)

        # Switch to Register Link
        self.switch_lbl = ctk.CTkLabel(self.card, text="Not registered? Click here to create an account.", font=("Segoe UI", 12), text_color="#1f538d", cursor="hand2")
        self.switch_lbl.pack(pady=(0, 30))
        self.switch_lbl.bind("<Button-1>", lambda e: self.app.show_register())

        # Back to Chat Link
        self.back_lbl = ctk.CTkLabel(self, text="← Back to Chat", font=("Segoe UI", 14), cursor="hand2")
        self.back_lbl.place(x=20, y=20)
        self.back_lbl.bind("<Button-1>", lambda e: self.app.show_chat())

    def attempt_login(self):
        email = self.email_entry.get()
        password = self.pass_entry.get()
        
        success, response = auth_handler.login_user(email, password)
        if success:
            self.error_lbl.configure(text="")
            self.email_entry.delete(0, "end")
            self.pass_entry.delete(0, "end")
            self.app.login_success(response) # response is the user dict here
        else:
            self.error_lbl.configure(text=response)


class RegisterView(ctk.CTkFrame):
    def __init__(self, master, app_controller):
        super().__init__(master, fg_color="transparent")
        self.app = app_controller

        self.card = ctk.CTkFrame(self, width=350, corner_radius=15)
        self.card.place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(self.card, text="Create Account", font=("Segoe UI", 24, "bold")).pack(pady=(30, 10))

        self.error_lbl = ctk.CTkLabel(self.card, text="", text_color="red", font=("Segoe UI", 12))
        self.error_lbl.pack()

        self.fname_entry = ctk.CTkEntry(self.card, width=280, height=40, placeholder_text="First Name")
        self.fname_entry.pack(pady=5)

        self.lname_entry = ctk.CTkEntry(self.card, width=280, height=40, placeholder_text="Last Name")
        self.lname_entry.pack(pady=5)

        self.email_entry = ctk.CTkEntry(self.card, width=280, height=40, placeholder_text="Email Address")
        self.email_entry.pack(pady=5)

        self.pass_entry = ctk.CTkEntry(self.card, width=280, height=40, placeholder_text="Password", show="*")
        self.pass_entry.pack(pady=5)

        self.reg_btn = ctk.CTkButton(self.card, text="Register", width=280, height=40, command=self.attempt_register)
        self.reg_btn.pack(pady=20)

        # Switch to Login Link
        self.switch_lbl = ctk.CTkLabel(self.card, text="Already have an account? Login here.", font=("Segoe UI", 12), text_color="#1f538d", cursor="hand2")
        self.switch_lbl.pack(pady=(0, 30))
        self.switch_lbl.bind("<Button-1>", lambda e: self.app.show_login())
        
        # Back to Chat Link
        self.back_lbl = ctk.CTkLabel(self, text="← Back to Chat", font=("Segoe UI", 14), cursor="hand2")
        self.back_lbl.place(x=20, y=20)
        self.back_lbl.bind("<Button-1>", lambda e: self.app.show_chat())

    def attempt_register(self):
        fname = self.fname_entry.get()
        lname = self.lname_entry.get()
        email = self.email_entry.get()
        password = self.pass_entry.get()

        if not all([fname, lname, email, password]):
            self.error_lbl.configure(text="Please fill in all fields.")
            return

        success, msg = auth_handler.register_user(fname, lname, email, password)
        if success:
            self.error_lbl.configure(text="Success! Please login.", text_color="green")
            # Clear fields
            for entry in (self.fname_entry, self.lname_entry, self.email_entry, self.pass_entry):
                entry.delete(0, "end")
            self.app.after(1500, self.app.show_login) # Automatically switch to login after 1.5s
        else:
            self.error_lbl.configure(text=msg, text_color="red")


class ProfileView(ctk.CTkFrame):
    def __init__(self, master, app_controller):
        super().__init__(master, fg_color="transparent")
        self.app = app_controller

        self.card = ctk.CTkFrame(self, width=350, corner_radius=15)
        self.card.place(relx=0.5, rely=0.4, anchor="center")

        self.avatar_lbl = ctk.CTkLabel(self.card, text="👤", font=("Segoe UI", 60))
        self.avatar_lbl.pack(pady=(30, 10))

        self.name_lbl = ctk.CTkLabel(self.card, text="", font=("Segoe UI", 20, "bold"))
        self.name_lbl.pack()

        self.email_lbl = ctk.CTkLabel(self.card, text="", font=("Segoe UI", 14), text_color="gray")
        self.email_lbl.pack(pady=(0, 30))

        self.logout_btn = ctk.CTkButton(self.card, text="Log Out", width=200, height=40, fg_color="#C62828", hover_color="#b71c1c", command=self.app.logout)
        self.logout_btn.pack(pady=(0, 30))

        # Back to Chat Link
        self.back_lbl = ctk.CTkLabel(self, text="← Back to Chat", font=("Segoe UI", 14), cursor="hand2")
        self.back_lbl.place(x=20, y=20)
        self.back_lbl.bind("<Button-1>", lambda e: self.app.show_chat())

    def update_details(self):
        """Refresh the profile card with the latest user data."""
        if self.app.current_user:
            self.name_lbl.configure(text=self.app.current_user["name"])
            self.email_lbl.configure(text=self.app.current_user["email"])


if __name__ == "__main__":
    app = NexusApp()
    app.mainloop()