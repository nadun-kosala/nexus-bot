# gui.py (ඔබගේ Frontend එක)
import customtkinter as ctk
from controller import get_bot_response  # Backend එක සම්බන්ධ කරගන්නා ස්ථානය

# UI එකේ Theme එක සැකසීම
ctk.set_appearance_mode("System")  # "Dark", "Light" හෝ "System"
ctk.set_default_color_theme("blue")

class ChatbotApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Nexus - Werdora Travel Assistant")
        self.geometry("600x700")

        # 1. Main Chat Display Area (පණිවිඩ පෙන්වන ස්ථානය)
        self.chat_display = ctk.CTkTextbox(self, width=550, height=500, state="disabled", font=("Arial", 14))
        self.chat_display.grid(row=0, column=0, columnspan=2, padx=20, pady=20)

        # 2. User Input Box (පණිවිඩය ටයිප් කරන ස්ථානය)
        self.user_input = ctk.CTkEntry(self, width=400, height=40, placeholder_text="Type your message here...")
        self.user_input.grid(row=1, column=0, padx=(20, 10), pady=10)

        # Enter බොත්තම එබූ විටත් පණිවිඩය යැවීමට
        self.bind('<Return>', lambda event: self.send_message())

        # 3. Send Button
        self.send_btn = ctk.CTkButton(self, text="Send", width=130, height=40, command=self.send_message)
        self.send_btn.grid(row=1, column=1, padx=(10, 20), pady=10)

        # ආරම්භක පණිවිඩය
        self.insert_message("Nexus", "Hello! I am Nexus. How can I help you plan your Sri Lanka tour today?")

    def insert_message(self, sender, message):
        """Chat box එකට පණිවිඩ ඇතුලත් කරන function එක"""
        self.chat_display.configure(state="normal")  # ලියන්න පුළුවන් විදියට open කිරීම
        self.chat_display.insert("end", f"{sender}: {message}\n\n")
        self.chat_display.configure(state="disabled") # නැවත Read-only කිරීම
        self.chat_display.yview("end") # අලුත්ම පණිවිඩයට Scroll කිරීම

    def send_message(self):
        """Send බොත්තම එබූ විට ක්‍රියාත්මක වන කොටස"""
        user_text = self.user_input.get().strip()
        
        if user_text != "":
            # 1. පරිශීලකයාගේ පණිවිඩය UI එකේ පෙන්වීම
            self.insert_message("You", user_text)
            self.user_input.delete(0, "end")  # Text box එක හිස් කිරීම

            # 2. Backend එකට පණිවිඩය යවා පිළිතුර ලබා ගැනීම (Decoupled Architecture)
            bot_reply = get_bot_response(user_text)

            # 3. Bot ගේ පිළිතුර UI එකේ පෙන්වීම
            self.insert_message("Nexus", bot_reply)

if __name__ == "__main__":
    app = ChatbotApp()
    app.mainloop()