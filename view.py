import logging
import queue
import sys
import os
import tkinter
import tkinter.font
from typing import Optional, Dict, Callable, Any, Tuple, SupportsIndex

import customtkinter
from PIL import Image, ImageTk
from customtkinter import CTkOptionMenu
from pysatochip.JCconstants import STATE_UNINITIALIZED

from FrameSeedkeeperGenerateSecretSelectType import FrameSeedkeeperGenerateSecretSelectType
from applicationMode import ApplicationMode
import constants
from constants import TYPE_PUBKEY, TYPE_DATA, TYPE_DESCRIPTOR, TYPE_2FA_SECRET, TYPE_ELECTRUM_MNEMONIC, \
    TYPE_BIP39_MNEMONIC, TYPE_MASTERSEED, TYPE_PASSWORD, TYPE_MASTER_PASSWORD, TYPE_CREDIT_CARD, \
    TYPE_IDENTITY
from controller import Controller
from frameCardAbout import FrameCardAbout
from frameCardAuthenticity import FrameCardAuthenticity
from frameCardChangePin import FrameCardChangePin
from frameCardConfigureNdef import FrameCardConfigureNdef
from frameCardEditLabel import FrameCardEditLabel
from frameCardFactoryReset import FrameCardFactoryReset
from frameCardImportSeed import FrameCardImportSeed
from frameCardSetupPin import FrameCardSetupPin
from frameCardSwitchNfc import FrameCardSwitchNfc
from frameMenuNoCard import FrameMenuNoCard
from frameMenuSatocash import FrameMenuSatocash
from frameMenuSatodime import FrameMenuSatodime
from frameMenuSeedkeeper import FrameMenuSeedkeeper
from frameMenuSeedkeeperBackup import FrameMenuSeedkeeperBackup
from frameMenuSettings import FrameMenuSettings
from frameMenuSettingsSatodime import FrameMenuSettingsSatodime
from frameSatochipResetSeed import FrameSatochipResetSeed
from frameSatocashBalances import FrameSatocashBalances
from frameSatocashExportTokenv4 import FrameSatocashExportTokenv4
from frameSatocashImportTokenv4 import FrameSatocashImportTokenv4
from frameSatodimeResetVault import FrameSatodimeResetVault
from frameSatodimeSealVault import FrameSatodimeSealVault
from frameSatodimeUnsealVault import FrameSatodimeUnsealVault
from frameSatodimeVault import FrameSatodimeVault
from frameSatodimeOverview import FrameSatodimeOverview
from frameSeedkeeperBackupCard import FrameSeedkeeperBackupCard
from frameSeedkeeperBackupResult import FrameSeedkeeperBackupResult
from frameSeedkeeperCardLogs import FrameSeedkeeperCardLogs
from frameSeedkeeperGenerateMnemonic import FrameSeedkeeperGenerateMnemonic
from frameSeedkeeperGeneratePassword import FrameSeedkeeperGeneratePassword
from frameSeedkeeperImportCreditCard import FrameSeedkeeperImportCreditCard
from frameSeedkeeperImportIdentity import FrameSeedkeeperImportIdentity
from frameSeedkeeperImportMnemonic import FrameSeedkeeperImportMnemonic
from frameSeedkeeperImportPassword import FrameSeedkeeperImportPassword
from frameSeedkeeperImportSecret import FrameSeedkeeperImportSecret
from frameSeedkeeperImportSimpleSecret import FrameSeedkeeperImportSimpleSecret
from frameSeedkeeperListSecrets import FrameSeedkeeperListSecrets
from frameSeedkeeperShowCreditCard import FrameSeedkeeperShowCreditCard
from frameSeedkeeperShowIdentity import FrameSeedkeeperShowIdentity
from frameSeedkeeperShowMasterPassword import FrameSeedkeeperShowMasterPassword
from frameSeedkeeperShowMnemonic import FrameSeedkeeperShowMnemonic
from frameSeedkeeperShowPassword import FrameSeedkeeperShowPasswordSecret
from frameSeedkeeperShowSimpleSecret import FrameSeedkeeperShowSecret
from frameStart import FrameStart
from frameWelcome import FrameWelcome
from utils import clear_copied_from_clipboard, enable_hand_cursor_on_linux

logger = logging.getLogger(__name__)

# Constants
BG_MAIN_MENU = "#21283b"
BG_BUTTON = "#e1e1e0"
BG_HOVER_BUTTON = "grey"
BUTTON_TEXT_COLOR = "white"
DEFAULT_BG_COLOR = "whitesmoke"
HIGHLIGHT_COLOR = "#D3D3D3"
MAIN_MENU_COLOR = "#202738"
BUTTON_COLOR = "#e1e1e0"
HOVER_COLOR = "grey"
TEXT_COLOR = "black"

ICON_PATH = "./pictures_db/"
MAIN_THREAD_CALLS_POLL_MS = 100


class View(customtkinter.CTk):
    def __init__(self):
        try:
            logger.info("Starting View.__init__()")
            # The UI hardcodes light backgrounds everywhere; without this, customtkinter follows
            # the OS appearance and macOS dark mode flips default text colors to near-white,
            # making labels invisible (issue #51).
            customtkinter.set_appearance_mode("light")
            # hand cursor over clickable widgets on Linux too (must be done before creating widgets)
            enable_hand_cursor_on_linux()
            super().__init__()

            self._resolve_font_family()

            # frame declaration
            # these frames will be created when needed using show_* methods
            self.welcome_frame = None
            self.start_frame = None
            # menu frames
            self.settings_menu_frame = None
            self.settings_satodime_menu_frame = None
            self.seedkeeper_menu_frame = None
            self.seedkeeper_backup_menu_frame = None
            self.satodime_menu_frame = None
            self.satocash_menu_frame = None
            # settings frames
            self.setup_card_frame = None
            self.about_frame = None
            self.authenticity_frame = None
            self.edit_label_frame = None
            self.edit_label_return_callback = None
            self.switch_nfc_frame = None
            self.switch_nfc_return_callback = None
            self.configure_ndef_frame = None
            self.configure_ndef_return_callback = None
            self.reset_seed_frame = None
            self.reset_seed_return_callback = None
            self.change_pin_frame = None
            self.seed_import_frame = None
            self.factory_reset_frame = None

            # seedkeeper secret frames
            self.list_secrets_frame = None
            self.seedkeeper_show_password_frame = None
            self.seedkeeper_show_mnemonic_frame = None
            self.seedkeeper_show_simple_secret_frame = None
            self.seedkeeper_show_master_password_frame = None
            self.seedkeeper_show_credit_card_frame = None
            self.seedkeeper_show_identity_frame = None
            # seedkeeper generate secret
            self.seedkeeper_generate_secret_frame = None
            self.seedkeeper_generate_mnemonic_frame = None
            self.seedkeeper_generate_password_frame = None
            # seedkeeper import secret
            self.seedkeeper_import_secret_frame = None
            self.seedkeeper_import_mnemonic_frame = None
            self.seedkeeper_import_password_frame = None
            self.seedkeeper_import_descriptor_frame = None
            self.seedkeeper_import_data_frame = None
            self.seedkeeper_import_credit_card_frame = None
            self.seedkeeper_import_identity_frame = None
            # seedkeeper logs
            self.seedkeeper_card_logs_frame = None
            # seedkeeper backup card
            self.seedkeeper_backup_card_frame = None
            self.seedkeeper_backup_result_frame = None

            # Satodime vaults
            self.satodime_overview_frame = None
            self.satodime_vault_frames = None # this is a list of frames, one for each vault
            self.satodime_unseal_vault_frame = None
            self.satodime_reset_vault_frame = None

            # satocash frames
            self.satocash_balances_frame = None
            self.satocash_import_tokenv4_frame = None
            self.satocash_export_tokenv4_frame = None

            # state
            # store seedkeeper secret headers
            self.secret_headers = None
            # should we update the list of headers?
            self.seedkeeper_secret_headers_need_update = True
            # should we update the list of vaults?
            self.satodime_vaults_need_update = True
            # app is in seedbackup mode (inserting/removing card should not trigger start screen!)
            self.appMode = ApplicationMode.Normal

            # calls posted by background threads, executed in the Tk main thread (see run_in_main_thread)
            self._main_thread_calls = queue.Queue()
            self.after(MAIN_THREAD_CALLS_POLL_MS, self._process_main_thread_calls)

            # Initializing controller
            self.controller = Controller(self)

            # Initializing main window
            self.main_window()

            # widgets
            self.icon_label = None  # popup icon+label called in different contexts todo: refactor
            self.show_button = None  # popup button called in different contexts todo: refactor

            if self.controller.cc is None:
                # PC/SC smartcard service unavailable (e.g. pcscd not running): inform and exit
                msg = ("Cannot connect to the smartcard service (PC/SC).\n\n"
                       "On Linux, install and start it with:\n"
                       "sudo apt install pcscd && sudo systemctl start pcscd\n\n"
                       "Then restart Satochip-Utils.")
                self.protocol("WM_DELETE_WINDOW", lambda: [self.destroy()])
                self.show("Smartcard service unavailable", msg, button_txt="Exit", cmd=self.destroy)
                return

            # Creating main frame
            self.main_frame = customtkinter.CTkFrame(self, width=1000, height=600, bg_color="white",
                                                     fg_color="white")
            self.main_frame.place(relx=0.5, rely=0.5, anchor="center")

            # Launching initialization starting with welcome view
            self.nocard_menu_frame = FrameMenuNoCard(self)
            self.welcome_frame = FrameWelcome(self)
            self.protocol("WM_DELETE_WINDOW", lambda: [self.on_close()])

            # A bug related to copy-paste is patched in tcl/tk v8.6.11:
            # https://arbitrary-but-fixed.net/2021/11/21/tk-disabled-text-copy-paste.html
            logger.debug(f"Tcl/Tk version {self.tk.call('info', 'patchlevel')}")

        except Exception as e:
            logger.critical(f"An unexpected error occurred in __init__: {e}", exc_info=True)

    def main_window(self):
        logger.debug("IN View.main_window")
        try:
            self.title("SATOCHIP UTILS")

            window_width = 1000
            window_height = 600
            logger.debug(f"Window dimensions set to width: {window_width}, height: {window_height}")

            screen_width = self.winfo_screenwidth()
            screen_height = self.winfo_screenheight()
            logger.debug(f"Screen dimensions obtained: width: {screen_width}, height: {screen_height}")

            center_x = int((screen_width - window_width) / 2)
            center_y = int((screen_height - window_height) / 2)
            logger.debug(f"Window position calculated: center_x: {center_x}, center_y: {center_y}")

            self.geometry(f'{window_width}x{window_height}+{center_x}+{center_y}')

        except Exception as e:
            logger.critical(f"An unexpected error occurred in main_window: {e}", exc_info=True)
        logger.debug("OUT View.main_window")

    def on_close(self):
        logger.info("IN View.on_close : Closing App")
        try:
            # Do not leave sensitive data copied by the app in the clipboard
            clear_copied_from_clipboard(self)

            # Disconnect the card without notifying the view (no UI update needed while closing)
            if self.controller.cc is not None:
                self.controller.cc.client = None
                self.controller.cc.card_disconnect()
                logger.debug("Card disconnected successfully")

            # Hide the window and leave the mainloop, the process then exits.
            # Widgets are not destroyed one by one: with customtkinter, this takes several seconds
            # when scrollbars are in hidden tabs (e.g. Satodime vault screens)
            self.withdraw()
            self.quit()
            logger.debug("Main window closed")
        except Exception as e:
            logger.error(f"An unexpected error occurred in on_close: {e}", exc_info=True)
        logger.debug("OUT View.on_close")

    def restart_app(self):
        self.destroy()
        os.execl(sys.executable, sys.executable, *sys.argv)

    def run_in_main_thread(self, func: Callable, *args):
        """Schedule func(*args) in the Tk main thread. Safe to call from any thread."""
        self._main_thread_calls.put((func, args))

    def _process_main_thread_calls(self):
        while True:
            try:
                func, args = self._main_thread_calls.get_nowait()
            except queue.Empty:
                break
            try:
                func(*args)
            except Exception as e:
                logger.error(f"Error in call from background thread: {e}", exc_info=True)
        self.after(MAIN_THREAD_CALLS_POLL_MS, self._process_main_thread_calls)

    ##############
    """ UTILS """

    # def convert_name_to_photo_image(self, filename):
    #     icon_path = f"{ICON_PATH}{filename}"
    #     image = Image.open(icon_path)
    #     image = image.resize((25, 25), Image.LANCZOS)
    #     photo_image = customtkinter.CTkImage(image)
    #     return photo_image

    def _resolve_font_family(self):
        """Pick a font family available on the system (fixes garbled text on Tails, issue #59)."""
        try:
            available = set(tkinter.font.families())
            for family in [constants.FONT_FAMILY] + constants.FONT_FAMILY_SUBSTITUTES:
                if family in available:
                    constants.FONT_FAMILY = family
                    break
            else:
                constants.FONT_FAMILY = "TkDefaultFont"
            # customtkinter's theme default ("Roboto" on Linux) is missing on minimal systems too
            customtkinter.ThemeManager.theme["CTkFont"]["family"] = constants.FONT_FAMILY
            logger.info(f"UI font family set to '{constants.FONT_FAMILY}'")
        except Exception as e:
            logger.warning(f"Could not resolve system fonts, keeping '{constants.FONT_FAMILY}': {e}")

    @staticmethod
    def make_text_bold(size=18):
        # logger.debug("make_text_bold start")
        result = customtkinter.CTkFont(weight="bold", size=size)
        return result

    def make_text_size_at(self, size=18):
        # logger.debug("make_text_size_at start")
        result = customtkinter.CTkFont(size=size)
        return result

    def create_header_for_welcome(self, frame=None):
        if frame is None:
            frame = self.welcome_frame

        icon_path = f"./pictures_db/welcome_logo.png"
        header = customtkinter.CTkFrame(frame, width=380, height=178, bg_color='white')
        header.place(relx=0.1, rely=0.03, anchor='nw')

        logo_canvas = customtkinter.CTkCanvas(header, width=400, height=400, bg='black')
        logo_canvas.place(relx=0.5, rely=0.5, anchor='center')

        image = Image.open(icon_path)
        photo = ImageTk.PhotoImage(image)

        logo_canvas_width = logo_canvas.winfo_reqwidth()
        logo_canvas_height = logo_canvas.winfo_reqheight()
        image_width = photo.width()
        image_height = photo.height()

        # Calculer la position pour centrer l'image
        x_center = (logo_canvas_width - image_width) // 2
        y_center = (logo_canvas_height - image_height) // 2

        # Afficher l'image dans le canvas au centre
        logo_canvas.create_image(x_center, y_center, anchor='nw', image=photo)
        logo_canvas.image = photo

    def create_frame(self, bg_fg_color: str = "whitesmoke", width: int = 1000, height: int = 600, frame=None) -> customtkinter.CTkFrame:
        logger.debug("View.create_frame() start")
        if frame is None:
            frame = self.main_frame

        new_frame = customtkinter.CTkFrame(
            frame,
            width=width,
            height=height,
            bg_color=bg_fg_color,
            fg_color=bg_fg_color)
        return new_frame

    def create_label(self, text, bg_fg_color: str = "whitesmoke", frame=None) -> customtkinter.CTkLabel:
        # logger.debug("view.create_label start")
        label = customtkinter.CTkLabel(
            frame,
            text=text,
            text_color="black",
            bg_color=bg_fg_color,
            fg_color=bg_fg_color,
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal")
        )
        return label

    def create_button(
            self,
            text: str = None,
            command=None,
            frame=None
    ) -> customtkinter.CTkButton:
        # logger.debug("View.create_button() start")

        button = customtkinter.CTkButton(
            frame,
            text=text,
            width=120, height=35, corner_radius=100,
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal"),
            bg_color='white', fg_color=MAIN_MENU_COLOR,
            hover_color=HOVER_COLOR,
            command=command)
        return button

    def create_menu_button(
            self,
            frame: customtkinter.CTkFrame,
            button_label: str,
            icon_name: str,
            rel_y: float,
            rel_x: float,
            state: str,
            command: Optional[Callable] = None,
            text_color: str = 'white',
    ) -> Optional[customtkinter.CTkButton]:

        icon_path = f"{ICON_PATH}{icon_name}"
        image = Image.open(icon_path)
        image = image.resize((25, 25), Image.LANCZOS)
        photo_image = customtkinter.CTkImage(image)

        button = customtkinter.CTkButton(
            frame,
            text=button_label,
            text_color=text_color,
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, weight="normal", size=18),
            image=photo_image,
            bg_color=BG_MAIN_MENU,
            fg_color=BG_MAIN_MENU,
            hover_color=BG_MAIN_MENU,
            compound="left",
            command=command,
            state=state,
            anchor="w"
        )
        # button.image = photo_image  # keep a reference!
        button.place(rely=rel_y, relx=rel_x, anchor="w")

        return button

    def create_entry(self, show_option: str = "", width=555, height=37, frame=None) -> customtkinter.CTkEntry:
        # logger.debug("create_entry start")
        entry = customtkinter.CTkEntry(
            frame, width=width, height=height, corner_radius=10,
            bg_color='white', fg_color=BUTTON_COLOR, border_color=BUTTON_COLOR,
            show=show_option, text_color='grey'
        )
        return entry

    def create_textbox(self, frame, width=555, height=37) -> customtkinter.CTkTextbox:
        # Créer la textbox avec les mêmes dimensions et styles que l'entrée
        textbox = customtkinter.CTkTextbox(
            frame,
            width=width, height=height, corner_radius=10,
            bg_color='white', fg_color=BG_BUTTON, border_color=BG_BUTTON,
            text_color='grey', wrap='word'
        )
        # Ajouter du padding pour centrer verticalement le texte
        #textbox.configure(pady=40)  # Ajustez le nombre pour mieux centrer
        return textbox

    def update_textbox(self, text_box, text):
        try:
            # logger.debug("update_textbox start")
            # Efface le contenu actuel
            text_box.delete(1.0, "end")
            # Inserting new text into the textbox
            text_box.insert("end", text)
        except Exception as e:
            logger.error(f"An unexpected error occurred in update_textbox: {e}", exc_info=True)

    def create_option_list(
            self,
            frame,
            options,
            default_value: Optional[str] = None,
            width: int = 300,

    ) -> Tuple[tkinter.StringVar, CTkOptionMenu]:
        logger.debug(f"Creating option list with options: {options}")
        variable = customtkinter.StringVar(value=default_value if default_value else options[0])
        option_menu = customtkinter.CTkOptionMenu(
            master=frame,
            variable=variable,
            values=options,
            width=width,
            fg_color=BG_BUTTON,  # Utilisez la même couleur que pour les entrées
            button_color=BG_BUTTON,  # Couleur du bouton déroulant
            button_hover_color=BG_HOVER_BUTTON,  # Couleur au survol du bouton
            dropdown_fg_color=BG_MAIN_MENU,  # Couleur de fond du menu déroulant
            dropdown_hover_color=BG_HOVER_BUTTON,  # Couleur au survol des options
            dropdown_text_color="white",  # Couleur du texte des options
            text_color="grey",  # Couleur du texte sélectionné
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=13, weight="normal"),
            dropdown_font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=13, weight="normal"),
            corner_radius=10,  # Même rayon de coin que les entrées
            cursor="hand2",
        )
        return variable, option_menu

    @staticmethod
    def create_background_photo(picture_path):
        try:
            logger.debug(f"create_background_photo method with path: {picture_path}")
            if getattr(sys, 'frozen', False):
                application_path = sys._MEIPASS
                logger.info(f"Running in a bundled application, application path: {application_path}")
            else:
                application_path = os.path.dirname(os.path.abspath(__file__))
                logger.info(f"Running in a regular script, application path: {application_path}")

            pictures_path = os.path.join(application_path, picture_path)
            logger.debug(f"Full path to background photo: {pictures_path}")

            background_image = Image.open(pictures_path)
            photo_image = ImageTk.PhotoImage(background_image)

            return photo_image
        except Exception as e:
            logger.error(f"An unexpected error occurred in create_background_photo: {e}", exc_info=True)
            return None

    def create_canvas(self, width=1000, height=600, frame=None) -> customtkinter.CTkCanvas:
        try:
            logger.debug("View.create_canvas() start")
            if frame is None:
                frame = self.main_frame
            canvas = customtkinter.CTkCanvas(frame, bg="whitesmoke", width=width, height=height)
            return canvas
        except Exception as e:
            logger.error(f"An unexpected error occurred in create_canvas: {e}", exc_info=True)
            return None

    def show(self, title, msg: str, button_txt="Ok", cmd=None, icon_path=None):
        try:
            logger.debug(f"Show Popup  {title} {msg}")

            # Création de la fenêtre popup
            popup = customtkinter.CTkToplevel(self)
            popup.title(title)
            popup.configure(fg_color='whitesmoke')
            logger.debug("Popup window created and titled")

            # closing the popup through the upper right 'x' does not execute command
            popup.protocol("WM_DELETE_WINDOW", lambda: close_no_execute())
            logger.debug("Popup close button disabled")

            popup_width = 600
            popup_height = 200

            # Rendre la fenêtre modale
            popup.transient(self)  # Set to be on top of the main window
            popup.wait_visibility()  # patch _tkinter.TclError: grab failed: window not viewable
            popup.grab_set()  # Grab all events
            logger.debug("Popup set to be modal")

            # Calcul pour centrer le popup par rapport à la fenêtre principale
            position_right = int(self.winfo_screenwidth() / 2 - popup_width / 2)
            position_down = int(self.winfo_screenheight() / 2 - popup_height / 2)
            popup.geometry(f"{popup_width}x{popup_height}+{position_right}+{position_down}")
            logger.debug("Popup window centered")

            # Ajouter une icône si icon_path est défini
            if icon_path:
                icon_image = Image.open(icon_path)
                icon = customtkinter.CTkImage(light_image=icon_image, size=(30, 30))
                self.icon_label = customtkinter.CTkLabel(
                    popup,
                    image=icon,
                    text=f"\n{msg}",
                    compound='top',
                    font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal")
                )
                self.icon_label.pack(pady=(20, 10))  # Ajout d'un padding différent pour l'icône
                logger.debug("Icon added to popup")
            else:
                # Ajout d'un label dans le popup
                label = customtkinter.CTkLabel(popup, text=msg,
                                               font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=14, weight="bold"))
                label.pack(pady=20)
                logger.debug("Label added to popup")

            def close_and_execute():
                if cmd:
                    popup.destroy()
                    cmd()
                else:
                    popup.destroy()

            def close_no_execute():
                popup.destroy()

            # Ajout d'un bouton pour fermer le popup
            self.show_button = customtkinter.CTkButton(
                popup, text=button_txt, fg_color=MAIN_MENU_COLOR,
                hover_color=HOVER_COLOR, bg_color='whitesmoke',
                width=120, height=35, corner_radius=34,
                font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal"),
                command=lambda: close_and_execute()
            )
            self.show_button.pack(pady=20)

        except Exception as e:
            logger.error(f"An error occurred in show: {e}", exc_info=True)
            raise

    #################
    """ MAIN MENU """

    def show_menu_frame(self):
        logger.debug("IN View.show_menu_frame start")
        if self.controller.cc.card_present:
            if self.controller.cc.card_type == "SeedKeeper" and self.controller.cc.setup_done:
                self.show_seedkeeper_menu()
            elif self.controller.cc.card_type == "Satodime":
                self.show_satodime_menu()
            elif self.controller.cc.card_type == "Satocash" and self.controller.cc.setup_done:
                self.show_satocash_menu()
            else:
                self.show_settings_menu()
        else:  # no card
            self.show_nocard_menu()

    def show_settings_menu(self):
        logger.debug("In show_settings_menu start")
        if self.settings_menu_frame is None:
            self.settings_menu_frame = FrameMenuSettings(self)
        self.settings_menu_frame.update_frame()
        self.settings_menu_frame.tkraise()

    def show_settings_satodime_menu(self):
        logger.debug("In show_settings_satodime_menu start")
        if self.settings_satodime_menu_frame is None:
            self.settings_satodime_menu_frame = FrameMenuSettingsSatodime(self)
        #self.settings_satodime_menu_frame.update_frame()
        self.settings_satodime_menu_frame.tkraise()

    def show_nocard_menu(self):
        logger.debug("IN View.show_settings_menu start")
        self.nocard_menu_frame.tkraise()

    def show_seedkeeper_menu(self):
        logger.debug("show_seedkeeper_menu start")
        if self.seedkeeper_menu_frame is None:
            self.seedkeeper_menu_frame = FrameMenuSeedkeeper(self)
        else:
            self.seedkeeper_menu_frame.tkraise()

    def show_satocash_menu(self):
        logger.debug("show_satocash_menu start")
        if self.satocash_menu_frame is None:
            self.satocash_menu_frame = FrameMenuSatocash(self)
        else:
            self.satocash_menu_frame.tkraise()

    def show_satodime_menu(self):
        logger.debug("show_satodime_menu start")
        if self.satodime_menu_frame is None:
            self.satodime_menu_frame = FrameMenuSatodime(self)
        self.satodime_menu_frame.update_frame()
        self.satodime_menu_frame.tkraise()

    def show_seedkeeper_backup_menu(self):
        logger.debug("show_seedkeeper_backup_menu start")
        if self.seedkeeper_backup_menu_frame is None:
            self.seedkeeper_backup_menu_frame = FrameMenuSeedkeeperBackup(self)
        self.seedkeeper_backup_menu_frame.tkraise()

    ################################
    """ UTILS FOR CARD CONNECTOR """

    def update_status(self, isConnected=None):
        try:
            if (self.appMode == ApplicationMode.FactoryResetV1 or
                    self.appMode == ApplicationMode.FactoryResetV2 or
                        self.appMode == ApplicationMode.FactoryResetV3):
                # we are in factory reset mode
                if isConnected is True:
                    logger.info(f"Card inserted for Reset Factory!")
                    self.show_button.configure(text='Click to reset', state='normal')

                elif isConnected is False:
                    logger.info(f"Card removed for Reset Factory!")
                    icon_path = "./pictures_db/insert_card_popup.png"
                    icon_image = Image.open(icon_path)
                    icon = customtkinter.CTkImage(light_image=icon_image, size=(30, 30))
                    self.icon_label.configure(image=icon)
                    self.show_button.configure(text='Insert card', state='disabled')

                else:  # None
                    pass

            elif self.appMode == ApplicationMode.SeedkeeperBackup:
                logger.debug("View.update_status start (seedkeeper backup mode)")
                # get card status (also cached in controller)
                card_status = self.controller.get_card_status()

            else:
                # normal mode
                logger.debug("View.update_status start (normal mode)")
                if isConnected is True:
                    # get card status (also cached in controller)
                    card_status = self.controller.get_card_status()

                    logger.debug(f"View.update_status card_type: {self.controller.cc.card_type}")

                    # do some actions according to card type
                    if self.controller.cc.card_type == "Satodime":
                        logger.debug("View.update_status satodime card inserted (normal mode)")
                        self.controller.satodime_on_connect()
                        logger.debug("View.update_status satodime satodime_get_vaults_info...")
                        self.controller.satodime_vaults_get_info()

                    # show start screen
                    if self.start_frame is not None:  # do not create frame now as it is not main thread
                        self.show_start_frame()

                elif isConnected is False:
                    # update state
                    # Seedkeeper: reset secret_headers to force update on reconnection
                    self.secret_headers = None
                    self.seedkeeper_secret_headers_need_update = True

                    # Satodime: reset ownership data and vault content
                    self.controller.cc.satodime_set_unlock_secret([])
                    self.controller.satodime_cancel_balance_fetch()
                    self.satodime_vault_frames = None
                    self.satodime_overview_frame = None

                    if self.start_frame is not None:  # do not create frame now as it is not main thread
                        self.show_start_frame()
                        self.show_nocard_menu()

                else:  # isConnected is None
                    logger.error("View.update_status isConnected is None (should not happen!)", exc_info=True)

        except Exception as e:
            logger.error(f"An unexpected error occurred in update_status method: {e}", exc_info=True)

    def update_verify_pin(self):  # todo: move in controller
        if self.controller.cc.card_type != "Satodime":
            if self.controller.cc.is_pin_set():
                self.controller.cc.card_verify_PIN_simple()
            else:
                self.controller.PIN_dialog(f'Enter the PIN of your {self.controller.cc.card_type}')

    def get_pin(self, msg):
        try:
            logger.debug("View.get_pin start")

            # Création d'une nouvelle fenêtre pour le popup
            popup = customtkinter.CTkToplevel(self)
            popup.title("PIN Required")
            popup.configure(fg_color='whitesmoke')
            popup.protocol("WM_DELETE_WINDOW", lambda: [popup.destroy()])  # Désactive le bouton de fermeture

            # Définition de la taille et position du popup
            popup_width = 400
            popup_height = 200

            position_right = int(self.winfo_screenwidth() / 2 - popup_width / 2)
            position_down = int(self.winfo_screenheight() / 2 - popup_height / 2)

            popup.geometry(f"{popup_width}x{popup_height}+{position_right}+{position_down}")
            logger.debug(
                f"Popup window geometry set to {popup_width}x{popup_height} at position ({position_right}, {position_down})")

            # Ajout d'un label avec une image dans le popup
            icon_image = Image.open("./pictures_db/change_pin_popup.jpg")
            icon = customtkinter.CTkImage(light_image=icon_image, size=(20, 20))
            icon_label = customtkinter.CTkLabel(
                popup, image=icon, text=msg,  # f"\nEnter the PIN code of your card.",
                compound='top',
                font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal")
            )
            icon_label.pack(pady=(0, 10))  # Ajout d'un padding différent pour l'icône
            logger.debug("Label added to popup")

            # Ajout d'un champ d'entrée
            passphrase_entry = customtkinter.CTkEntry(
                popup, show="*", corner_radius=10, border_width=0,
                width=229, height=37, bg_color='whitesmoke',
                fg_color=BUTTON_COLOR, text_color='grey')
            popup.after(100, passphrase_entry.focus_force)
            passphrase_entry.pack(pady=15)
            logger.debug("Entry field added to popup")

            # Variables pour stocker les résultats
            pin = None

            # Fonction pour soumettre la passphrase et fermer le popup
            def submit_passphrase():
                nonlocal pin
                pin = passphrase_entry.get()
                popup.destroy()

            # Bouton pour soumettre la passphrase
            submit_button = customtkinter.CTkButton(
                popup, bg_color='whitesmoke', fg_color=MAIN_MENU_COLOR,
                width=120, height=35, corner_radius=34,
                hover_color=HOVER_COLOR, text="Submit",
                command=submit_passphrase,
                font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal")
            )
            submit_button.pack(pady=10)
            logger.debug("Submit button added to popup")

            # Rendre la fenêtre modale
            popup.transient(self)  # Set to be on top of the main window
            popup.bind('<Return>', lambda event: submit_passphrase())
            logger.debug("Popup set to be on top of the main window")

            # Attendre que la fenêtre popup soit détruite
            self.wait_window(popup)
            logger.debug("Waiting for popup window to be destroyed")

            # Retourner les résultats
            return pin

        except Exception as e:
            logger.error(f"An error occurred in get_pin: {e}", exc_info=True)
            return None

    #############
    """ VIEWS """

    def show_start_frame(self):
        logger.debug("IN View.show_start_frame() start")
        if self.start_frame is None:
            self.start_frame = FrameStart(self)
        else:
            self.start_frame.update_frame()
            self.start_frame.tkraise()

        # show menu
        self.show_menu_frame()

    def show_setup_card_frame(self):
        if self.setup_card_frame is None:
            self.setup_card_frame = FrameCardSetupPin(self)
        self.setup_card_frame.tkraise()

    def show_seed_import_frame(self):
        if self.seed_import_frame is None:
            self.seed_import_frame = FrameCardImportSeed(self)
        self.seed_import_frame.tkraise()

    def show_change_pin_frame(self):
        if self.change_pin_frame is None:
            self.change_pin_frame = FrameCardChangePin(self)
        self.change_pin_frame.tkraise()

    def show_edit_label_frame(self, return_callback=None):
        self.edit_label_return_callback = return_callback if return_callback else self.show_start_frame
        if self.edit_label_frame is None:
            self.edit_label_frame = FrameCardEditLabel(self)
        else:
            self.edit_label_frame.update_frame()
        self.edit_label_frame.tkraise()

    def show_switch_nfc_frame(self, return_callback=None):
        self.switch_nfc_return_callback = return_callback if return_callback else self.show_start_frame
        if self.switch_nfc_frame is None:
            self.switch_nfc_frame = FrameCardSwitchNfc(self)
        else:
            self.switch_nfc_frame.update_frame()
        self.switch_nfc_frame.tkraise()

    def show_configure_ndef_frame(self, return_callback=None):
        self.configure_ndef_return_callback = return_callback if return_callback else self.show_start_frame
        if self.configure_ndef_frame is None:
            self.configure_ndef_frame = FrameCardConfigureNdef(self)
        else:
            self.configure_ndef_frame.update_frame()
        self.configure_ndef_frame.tkraise()

    def show_reset_seed_frame(self, return_callback=None):
        self.reset_seed_return_callback = return_callback if return_callback else self.show_start_frame
        if self.reset_seed_frame is None:
            self.reset_seed_frame = FrameSatochipResetSeed(self)
        else:
            self.reset_seed_frame.update_frame()
        self.reset_seed_frame.tkraise()

    def show_check_authenticity_frame(self):
        # verify PIN
        self.update_verify_pin()

        if self.authenticity_frame is None:
            self.authenticity_frame = FrameCardAuthenticity(self)
        else:
            self.authenticity_frame.update_frame()
        self.authenticity_frame.place()
        self.authenticity_frame.tkraise()

    def show_factory_reset_frame(self):
        if self.factory_reset_frame is None:
            self.factory_reset_frame = FrameCardFactoryReset(self)
        self.factory_reset_frame.tkraise()

        # show reset menu on the left
        # This menu force the user to cancel if he wants to leave reset process
        # By cancelling, the app is notified to leave ApplicationMode.SeedkeeperBackup back to normal mode
        # todo we reuse show_seedkeeper_backup_menu() since functionalities are the same
        self.show_seedkeeper_backup_menu()

    def show_about_frame(self):
        logger.debug("show_about_frame start")
        if self.about_frame is None:
            self.about_frame = FrameCardAbout(self)
        self.about_frame.update_frame()
        self.about_frame.tkraise()

    ####################################################################################################################
    """ METHODS TO DISPLAY A VIEW FROM SEEDKEEPER MENU SELECTION """

    # SEEDKEEPER MENU SELECTION
    def show_seedkeeper_list_secrets(self):
        try:
            logger.debug("show_view_my_secrets start")

            if self.secret_headers is None:
                # verify PIN
                self.update_verify_pin()
                # get list of secret headers
                self.secret_headers = self.controller.cc.seedkeeper_list_secret_headers()
                self.seedkeeper_secret_headers_need_update = True
                logger.debug(f"Fetched {len(self.secret_headers)} headers from card")

            if self.list_secrets_frame is None:
                self.list_secrets_frame = FrameSeedkeeperListSecrets(self)
            if self.seedkeeper_secret_headers_need_update is True:
                self.list_secrets_frame.update_frame(self.secret_headers)
            self.list_secrets_frame.tkraise()

        except Exception as ex:
            logger.error(f"Error in show_secrets: {ex}", exc_info=True)
            self.show(
                "ERROR",
                f"Failed to list secrets!\n{ex}",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

    def show_seedkeeper_secret(self, secret_header):
        logger.debug("show_view_secret start")
        # Managing export rights control
        secret = {}
        if secret_header['export_rights'] == 0x02:
            logger.warning(f"Export_rights: Not allowed for secret with id {secret_header['id']}")
            secret = secret_header
            secret['secret'] = 'Export failed: export not allowed by SeedKeeper policy.'
        else:
            logger.debug(f"Export rights allowed for secret with id {secret_header['id']}")
            try:
                secret = self.controller.cc.seedkeeper_export_secret(secret_header['id'])
            except Exception as ex:
                secret = secret_header
                secret['secret'] = f"Export failed: {str(ex)}"

        # show secret according to type
        if secret_header['type'] == TYPE_PASSWORD:
            self.show_password_secret(secret)
        elif secret_header['type'] == TYPE_MASTER_PASSWORD:
            self.show_master_password_secret(secret)
        elif secret_header['type'] == TYPE_CREDIT_CARD:
            self.show_credit_card_secret(secret)
        elif secret_header['type'] == TYPE_IDENTITY:
            self.show_identity_secret(secret)
        elif secret_header['type'] == TYPE_MASTERSEED:
            if secret['subtype'] == 0x00:
                # masterseed only (no mnemonic provided)
                self.show_simple_secret(secret)
            else:
                # masterseed-mnemonic (bip39)
                self.show_mnemonic_secret(secret)
        elif secret_header['type'] == TYPE_BIP39_MNEMONIC:
            self.show_mnemonic_secret(secret)
        elif secret_header['type'] == TYPE_ELECTRUM_MNEMONIC:
            self.show_mnemonic_secret(secret)
        elif (secret_header['type'] == TYPE_DESCRIPTOR or
              secret_header['type'] == TYPE_DATA or
              secret_header['type'] == TYPE_2FA_SECRET or
              secret_header['type'] == TYPE_PUBKEY
        ):
            self.show_simple_secret(secret)
        else:
            # default for unsupported type is to show raw secret in hex
            self.show_simple_secret(secret)

    def show_password_secret(self, secret):
        if self.seedkeeper_show_password_frame is None:
            self.seedkeeper_show_password_frame = FrameSeedkeeperShowPasswordSecret(self)
        self.seedkeeper_show_password_frame.update_frame(secret)
        self.seedkeeper_show_password_frame.tkraise()

    def show_mnemonic_secret(self, secret):
        if self.seedkeeper_show_mnemonic_frame is None:
            self.seedkeeper_show_mnemonic_frame = FrameSeedkeeperShowMnemonic(self)
        self.seedkeeper_show_mnemonic_frame.update_frame(secret)
        self.seedkeeper_show_mnemonic_frame.tkraise()

    def show_master_password_secret(self, secret):
        if self.seedkeeper_show_master_password_frame is None:
            self.seedkeeper_show_master_password_frame = FrameSeedkeeperShowMasterPassword(self)
        self.seedkeeper_show_master_password_frame.update_frame(secret)
        self.seedkeeper_show_master_password_frame.tkraise()

    def show_credit_card_secret(self, secret):
        if self.seedkeeper_show_credit_card_frame is None:
            self.seedkeeper_show_credit_card_frame = FrameSeedkeeperShowCreditCard(self)
        self.seedkeeper_show_credit_card_frame.update_frame(secret)
        self.seedkeeper_show_credit_card_frame.tkraise()

    def show_identity_secret(self, secret):
        if self.seedkeeper_show_identity_frame is None:
            self.seedkeeper_show_identity_frame = FrameSeedkeeperShowIdentity(self)
        self.seedkeeper_show_identity_frame.update_frame(secret)
        self.seedkeeper_show_identity_frame.tkraise()

    def show_simple_secret(self, secret):
        if self.seedkeeper_show_simple_secret_frame is None:
            self.seedkeeper_show_simple_secret_frame = FrameSeedkeeperShowSecret(self)
        self.seedkeeper_show_simple_secret_frame.update_frame(secret)
        self.seedkeeper_show_simple_secret_frame.tkraise()

    """ Generate Secret"""

    def show_generate_secret(self):
        if self.seedkeeper_generate_secret_frame is None:
            self.seedkeeper_generate_secret_frame = FrameSeedkeeperGenerateSecretSelectType(self)
        self.seedkeeper_generate_secret_frame.tkraise()

    def show_generate_mnemonic(self):
        if self.seedkeeper_generate_mnemonic_frame is None:
            self.seedkeeper_generate_mnemonic_frame = FrameSeedkeeperGenerateMnemonic(self)
        self.seedkeeper_generate_mnemonic_frame.tkraise()

    def show_generate_password(self):
        if self.seedkeeper_generate_password_frame is None:
            self.seedkeeper_generate_password_frame = FrameSeedkeeperGeneratePassword(self)
        self.seedkeeper_generate_password_frame.tkraise()

    """ Import Secret"""

    def show_import_secret(self):
        if self.seedkeeper_import_secret_frame is None:
            self.seedkeeper_import_secret_frame = FrameSeedkeeperImportSecret(self)
        self.seedkeeper_import_secret_frame.tkraise()

    def show_import_mnemonic(self):
        if self.seedkeeper_import_mnemonic_frame is None:
            self.seedkeeper_import_mnemonic_frame = FrameSeedkeeperImportMnemonic(self)
        self.seedkeeper_import_mnemonic_frame.tkraise()

    def show_import_password(self):
        if self.seedkeeper_import_password_frame is None:
            self.seedkeeper_import_password_frame = FrameSeedkeeperImportPassword(self)
        self.seedkeeper_import_password_frame.tkraise()

    def show_import_descriptor(self):
        if self.seedkeeper_import_descriptor_frame is None:
            self.seedkeeper_import_descriptor_frame = FrameSeedkeeperImportSimpleSecret(self, "descriptor")
        self.seedkeeper_import_descriptor_frame.tkraise()

    def show_import_data(self):
        if self.seedkeeper_import_data_frame is None:
            self.seedkeeper_import_data_frame = FrameSeedkeeperImportSimpleSecret(self, "data")
        self.seedkeeper_import_data_frame.tkraise()

    def show_import_credit_card(self):
        if self.seedkeeper_import_credit_card_frame is None:
            self.seedkeeper_import_credit_card_frame = FrameSeedkeeperImportCreditCard(self)
        self.seedkeeper_import_credit_card_frame.tkraise()

    def show_import_identity(self):
        if self.seedkeeper_import_identity_frame is None:
            self.seedkeeper_import_identity_frame = FrameSeedkeeperImportIdentity(self)
        self.seedkeeper_import_identity_frame.tkraise()

    """ BACKUP CARD"""

    def show_backup_card(self):
        # set application mode to seedkeeper backup (avoid interruption on card insertion/removal)
        self.appMode = ApplicationMode.SeedkeeperBackup
        if self.seedkeeper_backup_card_frame is None:
            self.seedkeeper_backup_card_frame = FrameSeedkeeperBackupCard(self)
        self.seedkeeper_backup_card_frame.backup_start()
        self.seedkeeper_backup_card_frame.tkraise()

        # show backup menu on the left
        # This menu force the user to cancel if he wants to leave backup process
        # By cancelling, the app is notified to leave ApplicationMode.SeedkeeperBackup back to normal mode
        self.show_seedkeeper_backup_menu()

    def show_backup_result(self, is_backup_error, backup_logs):
        if self.seedkeeper_backup_result_frame is None:
            self.seedkeeper_backup_result_frame = FrameSeedkeeperBackupResult(self)
        self.seedkeeper_backup_result_frame.update_frame(is_backup_error, backup_logs)
        self.seedkeeper_backup_result_frame.tkraise()

    """ CARD LOGS"""

    def show_card_logs(self):

        # verify PIN
        self.update_verify_pin()
        # get logs from card
        total_number_of_logs, total_number_available_logs, logs = self.controller.get_card_logs()

        if self.seedkeeper_card_logs_frame is None:
            self.seedkeeper_card_logs_frame = FrameSeedkeeperCardLogs(self)
        self.seedkeeper_card_logs_frame.update_frame(logs)
        self.seedkeeper_card_logs_frame.tkraise()


    ####################################################################################################################
    """ METHODS TO DISPLAY A VIEW FROM SATODIME MENU SELECTION """

    # SEEDKEEPER MENU SELECTION
    def show_satodime_overview(self):
        try:
            logger.debug("show_satodime_overview start")

            # todo: get satodime info

            if self.satodime_overview_frame is None:
                self.satodime_overview_frame = FrameSatodimeOverview(self)
                self.satodime_overview_frame.update_frame()
            # if self.satodime_vaults_need_update is True:
            #     self.satodime_overview_frame.update_frame()
            self.satodime_overview_frame.tkraise()

        except Exception as ex:
            logger.error(f"Error in show_satodime_overview: {ex}", exc_info=True)
            self.show(
                "ERROR",
                f"Failed to list vaults!\n{ex}",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

    def refresh_satodime_vault_balance(self, vault_nbr: SupportsIndex):
        """Fetch up-to-date balances of a vault in the background (see on_satodime_balance_fetched)"""
        logger.debug(f"refresh_satodime_vault_balance start vault: {vault_nbr}")
        if self.controller.satodime_fetch_balance_async(vault_nbr, user_request=True):
            self.update_satodime_vault_balance_frames(vault_nbr)  # show "Loading..."

    def on_satodime_balance_fetched(self, vault_nbr: int, generation: int, is_ok: bool, user_request: bool):
        """Called in the main thread once the balances of a vault have been fetched"""
        if generation != self.controller.satodime_fetch_generation:
            return  # card removed in the meantime
        self.update_satodime_vault_balance_frames(vault_nbr)
        if user_request and not is_ok:
            self.show(
                "ERROR",
                "Failed to refresh balance!\nPlease check your internet connection and try again.",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

    def update_satodime_vault_balance_frames(self, vault_nbr: SupportsIndex):
        """Refresh every frame displaying the balances of a vault, from cached data"""
        if self.satodime_overview_frame is not None:
            self.satodime_overview_frame.update_frame_vault(vault_nbr)
        if self.satodime_vault_frames is not None and isinstance(self.satodime_vault_frames[vault_nbr], FrameSatodimeVault):
            self.satodime_vault_frames[vault_nbr].update_balance(vault_nbr)

    def show_satodime_vault(self, vault_nbr: SupportsIndex):
        try:
            logger.debug(f"show_satodime_vault start vault: {vault_nbr}")
            if self.satodime_vault_frames is None:
                self.satodime_vault_frames = self.controller.satodime_nb_vaults*[None]

            # show vault frame depending on state
            if self.controller.satodime_vaults_status[vault_nbr] == STATE_UNINITIALIZED:
                if self.satodime_vault_frames[vault_nbr] is None:
                    self.satodime_vault_frames[vault_nbr] = FrameSatodimeSealVault(self)
                    self.satodime_vault_frames[vault_nbr].update_frame(vault_nbr)
                self.satodime_vault_frames[vault_nbr].tkraise()
            else:
                if self.satodime_vault_frames[vault_nbr] is None:
                    self.satodime_vault_frames[vault_nbr] = FrameSatodimeVault(self)
                    self.satodime_vault_frames[vault_nbr].update_frame(vault_nbr)
                self.satodime_vault_frames[vault_nbr].tkraise()

        except Exception as ex:
            logger.error(f"Error in show_satodime_vault: {ex}", exc_info=True)
            self.show(
                "ERROR",
                f"Failed to list vaults!\n{ex}",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

    def show_satodime_unseal_vault(self, vault_nbr: SupportsIndex):
        try:
            logger.debug(f"show_satodime_unseal_vault start vault: {vault_nbr}")
            if self.satodime_unseal_vault_frame is None:
                self.satodime_unseal_vault_frame = FrameSatodimeUnsealVault(self)
            self.satodime_unseal_vault_frame.update_frame(vault_nbr)
            self.satodime_unseal_vault_frame.tkraise()

        except Exception as ex:
            logger.error(f"Error in show_satodime_unseal_vault: {ex}", exc_info=True)

    def show_satodime_reset_vault(self, vault_nbr: SupportsIndex):
        try:
            logger.debug(f"show_satodime_reset_vault start vault: {vault_nbr}")
            if self.satodime_reset_vault_frame is None:
                self.satodime_reset_vault_frame = FrameSatodimeResetVault(self)
            self.satodime_reset_vault_frame.update_frame(vault_nbr)
            self.satodime_reset_vault_frame.tkraise()

        except Exception as ex:
            logger.error(f"Error in show_satodime_reset_vault: {ex}", exc_info=True)


    ####################################################################################################################
    """ METHODS TO DISPLAY A VIEW FROM SATOCASH MENU SELECTION """

    def show_satocash_balances(self):
        try:
            logger.debug(f"show_satocash_balances start")
            if self.satocash_balances_frame is None:
                self.satocash_balances_frame = FrameSatocashBalances(self)

            # get balances from card
            status_dic, mint_urls, amount_unspent_by_mints, amount_spent_by_mints = self.controller.satocash_get_balances("sat")

            # update frame
            self.satocash_balances_frame.update_frame(mint_urls, amount_unspent_by_mints, amount_spent_by_mints)
            self.satocash_balances_frame.tkraise()

        except Exception as ex:
            logger.error(f"Error in show_satocash_balances: {ex}", exc_info=True)
            self.show(
                "ERROR",
                f"Failed to fetch Satocash balances: {ex}",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

    def show_satocash_import_tokenv4(self):
        try:
            logger.debug(f"show_satocash_import_tokenv4 start")
            if self.satocash_import_tokenv4_frame is None:
                self.satocash_import_tokenv4_frame = FrameSatocashImportTokenv4(self)

            # update frame
            self.satocash_import_tokenv4_frame.update_frame()
            self.satocash_import_tokenv4_frame.tkraise()
        except Exception as ex:
            logger.error(f"Error in show_satocash_import_tokenv4: {ex}", exc_info=True)
            self.show(
                "ERROR",
                f"Failed to import token into Satocash: {ex}",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

    def show_satocash_export_tokenv4(self):
        try:
            logger.debug(f"show_satocash_export_tokenv4 start")
            if self.satocash_export_tokenv4_frame is None:
                self.satocash_export_tokenv4_frame = FrameSatocashExportTokenv4(self)

            # update frame
            self.satocash_export_tokenv4_frame.tkraise()
        except Exception as ex:
            logger.error(f"Error in show_satocash_export_tokenv4: {ex}", exc_info=True)
            self.show(
                "ERROR",
                f"Failed to export token into Satocash: {ex}",
                "Ok",
                None,
                "./pictures_db/error_popup_red.png"
            )

