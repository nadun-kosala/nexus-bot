import sys

try:
    import tkinter as _tk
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

from controller import get_bot_response

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

class ChatbotApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Nexus - Werdora Travel Assistant")
        self.geometry("600x700")

        self.chat_display = ctk.CTkTextbox(self, width=550, height=500, state="disabled", font=("Arial", 14))
        self.chat_display.grid(row=0, column=0, columnspan=2, padx=20, pady=20)

        self.user_input = ctk.CTkEntry(self, width=400, height=40, placeholder_text="Type your message here...")
        self.user_input.grid(row=1, column=0, padx=(20, 10), pady=10)

        self.bind('<Return>', lambda event: self.send_message())

        self.send_btn = ctk.CTkButton(self, text="Send", width=130, height=40, command=self.send_message)
        self.send_btn.grid(row=1, column=1, padx=(10, 20), pady=10)

        self.insert_message("Nexus", "Hello! I am Nexus. How can I help you plan your Sri Lanka tour today?")

    def insert_message(self, sender, message):
        """Chat box එකට පණිවිඩ ඇතුලත් කරන function එක"""
        self.chat_display.configure(state="normal")
        self.chat_display.insert("end", f"{sender}: {message}\n\n")
        self.chat_display.configure(state="disabled")
        self.chat_display.yview("end")

    def send_message(self):
        """Send බොත්තම එබූ විට ක්‍රියාත්මක වන කොටස"""
        user_text = self.user_input.get().strip()
        
        if user_text != "":
            self.insert_message("You", user_text)
            self.user_input.delete(0, "end") 

            bot_reply = get_bot_response(user_text)

            self.insert_message("Nexus", bot_reply)

if __name__ == "__main__":
    app = ChatbotApp()
    app.mainloop()