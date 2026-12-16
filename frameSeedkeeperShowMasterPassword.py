import customtkinter
import logging

import constants
from constants import MAIN_MENU_COLOR, HOVER_COLOR, BG_MAIN_MENU, BG_HOVER_BUTTON
from framePopup import FramePopup
from frameWidgetHeader import FrameWidgetHeader
import passwordDerivation
from passwordDerivation import (LOWERCASE, UPPERCASE, DIGITS, SYMBOLS, TYPE_BIP39, MAX_COUNTER,
                                MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH, DEFAULT_PASSWORD_LENGTH,
                                BIP39_WORDS, DEFAULT_BIP39_WORDS)
from utils import (show_qr_code, create_icon_button, create_qr_button, create_copy_button, copy_to_clipboard,
                   set_textbox_visibility, update_entry, make_textbox_readonly, convert_name_to_photo_image)

logger = logging.getLogger(__name__)

TYPE_OPTION_PASSWORD = "Password"
TYPE_OPTION_BIP39 = "BIP39 mnemonic"


class FrameSeedkeeperShowMasterPassword(customtkinter.CTkFrame):
    """Details of a Master Password secret (type 0x91), with password derivation."""

    def __init__(self, master):
        super().__init__(master)

        logger.debug("FrameSeedkeeperShowMasterPassword init")

        try:
            self.derive_popup = None  # FramePopupDeriveMasterPassword, if open

            # Creating new frame
            self.configure(
                width=750, height=600,
                bg_color="whitesmoke", fg_color="whitesmoke"
            )

            # Creating header
            self.header = FrameWidgetHeader(
                "Master Password details",
                "password_icon.png",
                frame=self
            )
            self.header.place(relx=0.05, rely=0.05, anchor="nw")

            # y-offset
            rely = 0.15

            # Create field for label
            self.label_label = master.create_label("Label:", frame=self)
            self.label_label.place(relx=0.05, rely=rely, anchor="nw")
            # Create field for fingerprint, on the same row as label (right-aligned with other fields)
            self.fingerprint_label = master.create_label("Fingerprint:", frame=self)
            self.fingerprint_label.place(relx=0.59, rely=rely, anchor="nw")
            rely += 0.05
            self.label_entry = master.create_entry(width=385, frame=self)
            self.label_entry.place(relx=0.05, rely=rely, anchor="nw")
            self.fingerprint_entry = master.create_entry(width=150, frame=self)
            self.fingerprint_entry.place(relx=0.59, rely=rely, anchor="nw")
            rely += 0.1

            # Create master password field (hex)
            self.secret_label = master.create_label("Master password (hex):", frame=self)
            self.secret_label.place(relx=0.05, rely=rely, anchor="nw")
            self.secret_qr_button = create_qr_button(self, self.secret_label)  # command set in update_frame()
            self.secret_copy_button = create_copy_button(self, self.secret_qr_button)  # command set in update_frame()
            rely += 0.05
            self.secret_textbox = master.create_textbox(frame=self)
            self.secret_textbox.place(relx=0.05, rely=rely, relheight=0.23, anchor="nw")
            make_textbox_readonly(self.secret_textbox)  # display-only, selection/copy kept

            # Create action buttons

            # derive password
            self.derive_button = master.create_button(
                text="Derive password",
                command=lambda: None,  # will be updated in update_frame()
                frame=self
            )
            self.derive_button.place(relx=0.53, rely=0.95, anchor="e")
            # delete
            self.delete_button = master.create_button(
                text="Delete secret",
                command=lambda: None,  # will be updated in update_frame()
                frame=self
            )
            self.delete_button.place(relx=0.75, rely=0.95, anchor="e")
            # show
            self.secret_visible = False  # secrets are hidden by default (#45)
            self.exportable = True  # updated in update_frame()
            self.secret_decoded = ""
            self.show_button = master.create_button(
                text="Show",
                command=lambda: self.set_secret_visibility(not self.secret_visible),
                frame=self
            )
            self.show_button.place(relx=0.95, rely=0.95, anchor="e")

            # place frame
            self.place(relx=1.0, rely=0.5, anchor="e")

        except Exception as e:
            logger.error(f"FrameSeedkeeperShowMasterPassword init error: {e}", exc_info=True)

    def set_secret_visibility(self, visible: bool):
        # show secret in plaintext or masked; the button proposes the opposite action
        # an 'export not allowed' message is not a secret: always shown, with show/hide button disabled
        visible = visible or not self.exportable
        self.secret_visible = visible
        set_textbox_visibility(self.secret_textbox, self.secret_decoded, visible)
        self.show_button.configure(
            text="Hide" if visible and self.exportable else "Show",
            state="normal" if self.exportable else "disabled"
        )

    def close_derive_popup(self):
        if self.derive_popup is not None:
            try:
                if self.derive_popup.winfo_exists():
                    self.derive_popup.destroy()
            except Exception as e:
                logger.warning(f"Failed to close derivation popup: {e}")
            self.derive_popup = None

    def open_derive_popup(self, secret):
        self.close_derive_popup()
        self.derive_popup = FramePopupDeriveMasterPassword(self.master, secret)

    def update_frame(self, secret):
        logger.debug(f"update_frame() secret id: {secret.get('id')} type: {secret.get('type')}")
        # a derivation popup opened for another secret must not stay open
        self.close_derive_popup()

        update_entry(self.label_entry, secret.get('label', ""))
        # fingerprint is part of the secret header: available even if export is not allowed
        update_entry(self.fingerprint_entry, secret.get('fingerprint', ""))

        # Decode secret and update textbox (if export allowed)
        self.exportable = (secret['export_rights'] != 0x02)
        if secret['export_rights'] == 0x02:
            secret_decoded = 'Export failed: export not allowed by SeedKeeper policy.'
        else:
            secret = self.master.controller.decode_master_password(secret)
            secret_decoded = secret['secret_decoded']
        self.secret_decoded = secret_decoded  # used by set_secret_visibility()

        # qr-code & copy to clipboard (use decoded value, as the widget may be masked)
        self.secret_qr_button.configure(
            command=lambda data=secret_decoded: show_qr_code(data, self.master, "Master password")
        )
        self.secret_copy_button.configure(
            command=lambda data=secret_decoded: copy_to_clipboard(self, data)
        )

        # secret is hidden by default
        self.set_secret_visibility(False)

        # derive button
        # the derivation is performed by the card, which enforces its own export policy
        secret_info = {
            'id': secret['id'],
            'label': secret.get('label', ""),
            'fingerprint': secret.get('fingerprint', ""),
        }
        self.derive_button.configure(command=lambda info=secret_info: self.open_derive_popup(info))

        # delete button
        self.delete_button.configure(
            command=lambda:
                FramePopup(
                    self.master,
                    "WARNING",
                    "Do you really want to delete this secret? \nThis operation is irreversible!",
                    "Yes",
                    lambda sid=secret['id']: self.master.controller.seedkeeper_reset_secret(sid),
                    './pictures_db/error_popup_red.png',
                    button2_txt="Cancel",
                    cmd2=lambda: None,
                )
        )


class FramePopupDeriveMasterPassword(customtkinter.CTkToplevel):
    """Popup to derive a password from a master password stored in the card.

    Domain, login and counter define the salt sent to the card; type, length and
    character sets define how the 64 derived bytes are rendered (see passwordDerivation.py).
    Nothing is saved: parameters and derived password only live in this window.
    """

    WIDTH = 640
    HEIGHT = 600

    def __init__(self, view, secret_info):
        super().__init__(view)
        logger.debug("FramePopupDeriveMasterPassword init")

        self.view = view
        self.sid = secret_info['id']
        self.derived_password = ""
        self.output_visible = False

        try:
            self.title("Derive password")
            self.configure(fg_color='whitesmoke')
            self.resizable(False, False)
            position_right = int(view.winfo_screenwidth() / 2 - self.WIDTH / 2)
            position_down = int(view.winfo_screenheight() / 2 - self.HEIGHT / 2)
            self.geometry(f"{self.WIDTH}x{self.HEIGHT}+{position_right}+{position_down}")
            self.protocol("WM_DELETE_WINDOW", self.close)

            font = customtkinter.CTkFont(family=constants.FONT_FAMILY, size=14, weight="normal")
            x_label = 20  # x of the field labels
            x_field = 150  # x of the input widgets
            field_width = 450

            # title: master password used
            title = f"Master password: {secret_info.get('label') or '(no label)'}"
            if secret_info.get('fingerprint'):
                title += f"  [{secret_info['fingerprint']}]"
            self.title_label = customtkinter.CTkLabel(
                self, text=title, text_color="black",
                font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=16, weight="bold"),
                wraplength=self.WIDTH - 40, justify="left"
            )
            self.title_label.place(x=x_label, y=15, anchor="nw")

            y = 60
            row = 47

            # salt parameters: domain, login, counter
            # (variables traced, so that a derived password never stays displayed for other parameters)
            self.domain_var = customtkinter.StringVar(value="")
            self.login_var = customtkinter.StringVar(value="")
            self.counter_var = customtkinter.StringVar(value="0")

            self._create_field_label("Domain:", x_label, y)
            self.domain_entry = view.create_entry(width=field_width, height=33, frame=self)
            self.domain_entry.configure(textvariable=self.domain_var, text_color="black", bg_color="whitesmoke")
            self.domain_entry.place(x=x_field, y=y, anchor="nw")
            y += row

            self._create_field_label("Login:", x_label, y)
            self.login_entry = view.create_entry(width=field_width, height=33, frame=self)
            self.login_entry.configure(textvariable=self.login_var, text_color="black", bg_color="whitesmoke")
            self.login_entry.place(x=x_field, y=y, anchor="nw")
            y += row

            self._create_field_label("Counter:", x_label, y)
            self.counter_entry = view.create_entry(width=120, height=33, frame=self)
            self.counter_entry.configure(textvariable=self.counter_var, text_color="black", bg_color="whitesmoke")
            self.counter_entry.place(x=x_field, y=y, anchor="nw")
            self.counter_hint = customtkinter.CTkLabel(
                self, text="Increase it to get a new password for the same domain and login",
                text_color="grey", font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=12)
            )
            self.counter_hint.place(x=x_field + 130, y=y + 3, anchor="nw")
            y += row

            # rendering parameters: type
            self._create_field_label("Type:", x_label, y)
            self.type_var, self.type_menu = view.create_option_list(
                self, [TYPE_OPTION_PASSWORD, TYPE_OPTION_BIP39], TYPE_OPTION_PASSWORD, width=200
            )
            self.type_menu.configure(command=lambda _value: self.update_type_options())
            self.type_menu.place(x=x_field, y=y, anchor="nw")
            y += row

            # type 'password': length & character sets
            self.options_y = y
            self.length_var = customtkinter.StringVar(value=str(DEFAULT_PASSWORD_LENGTH))
            self.length_label = self._create_field_label("Length:", x_label, y)
            self.length_entry = view.create_entry(width=120, height=33, frame=self)
            self.length_entry.configure(textvariable=self.length_var, text_color="black", bg_color="whitesmoke")
            self.length_entry.place(x=x_field, y=y, anchor="nw")
            self.length_hint = customtkinter.CTkLabel(
                self, text=f"{MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters",
                text_color="grey", font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=12)
            )
            self.length_hint.place(x=x_field + 130, y=y + 3, anchor="nw")

            self.charsets_y = y + row
            self.charsets_label = self._create_field_label("Characters:", x_label, self.charsets_y)
            self.charset_vars = {}
            self.charset_checkboxes = []
            x = x_field
            for bit, text in ((LOWERCASE, "a-z"), (UPPERCASE, "A-Z"), (DIGITS, "0-9"), (SYMBOLS, "!#$%...")):
                var = customtkinter.IntVar(value=bit)  # all sets enabled by default
                checkbox = customtkinter.CTkCheckBox(
                    self, text=text, variable=var, onvalue=bit, offvalue=0,
                    command=self.clear_output,
                    font=font, text_color="black",
                    checkmark_color=BG_MAIN_MENU, fg_color=BG_HOVER_BUTTON
                )
                checkbox.place(x=x, y=self.charsets_y + 4, anchor="nw")
                self.charset_vars[bit] = var
                self.charset_checkboxes.append((checkbox, x))
                x += 110

            # type 'BIP39 mnemonic': number of words
            self.words_label = self._create_field_label("Words:", x_label, y)
            self.words_var, self.words_menu = view.create_option_list(
                self, [str(w) for w in BIP39_WORDS], str(DEFAULT_BIP39_WORDS), width=120
            )
            self.words_menu.configure(command=lambda _value: self.clear_output())

            y = self.charsets_y + row + 5

            # output: derived password, hidden by default
            self.output_label = self._create_field_label("Derived password:", x_label, y)
            self.eye_icon = convert_name_to_photo_image("eye_icon.png", 24, 24)
            self.eye_off_icon = convert_name_to_photo_image("eye_off_icon.png", 24, 24)
            self.visibility_button = create_icon_button(
                self, self.output_label, "eye_icon.png",
                command=lambda: self.set_output_visibility(not self.output_visible)
            )
            self.output_qr_button = create_qr_button(self, self.visibility_button, command=self.show_output_qr)
            self.output_copy_button = create_copy_button(
                self, self.output_qr_button, command=lambda: self.copy_output()
            )
            y += 32
            self.output_textbox = view.create_textbox(frame=self, width=self.WIDTH - 2 * x_label, height=85)
            self.output_textbox.configure(
                bg_color="whitesmoke", text_color="black",
                font=customtkinter.CTkFont(family="Courier", size=15, weight="normal")
            )
            self.output_textbox.place(x=x_label, y=y, anchor="nw")
            make_textbox_readonly(self.output_textbox)  # display-only, selection/copy kept

            # action buttons
            button_font = customtkinter.CTkFont(family=constants.FONT_FAMILY, size=18, weight="normal")
            self.close_button = customtkinter.CTkButton(
                self, text="Close", command=self.close,
                width=120, height=35, corner_radius=34, font=button_font,
                bg_color='whitesmoke', fg_color=MAIN_MENU_COLOR, hover_color=HOVER_COLOR
            )
            self.close_button.place(relx=0.5, x=-10, rely=1.0, y=-20, anchor="se")
            self.derive_button = customtkinter.CTkButton(
                self, text="Derive password", command=self.derive,
                width=160, height=35, corner_radius=34, font=button_font,
                bg_color='whitesmoke', fg_color=MAIN_MENU_COLOR, hover_color=HOVER_COLOR
            )
            self.derive_button.place(relx=0.5, x=10, rely=1.0, y=-20, anchor="sw")

            # clear any derived password when a parameter changes
            for var in (self.domain_var, self.login_var, self.counter_var, self.length_var):
                var.trace_add("write", lambda *_args: self.clear_output())

            self.update_type_options()
            self.set_output_visibility(False)

            # modal window on top of the main window
            self.transient(view)
            self.wait_visibility()  # patch _tkinter.TclError: grab failed: window not viewable
            self.grab_set()
            # child popups (QR code, errors) take the grab: take it back when they are closed
            self.bind("<FocusIn>", self._regrab, add="+")
            self.bind("<Return>", lambda _event: self.derive())
            self.after(100, self.domain_entry.focus_force)

        except Exception as e:
            logger.error(f"FramePopupDeriveMasterPassword init error: {e}", exc_info=True)

    def _create_field_label(self, text, x, y):
        label = customtkinter.CTkLabel(
            self, text=text, text_color="black",
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=16, weight="normal")
        )
        label.place(x=x, y=y + 2, anchor="nw")
        return label

    def _regrab(self, _event=None):
        try:
            if self.winfo_exists() and self.grab_current() is None:
                self.grab_set()
        except Exception:
            pass  # another window still holds the grab

    def is_bip39(self) -> bool:
        return self.type_var.get() == TYPE_OPTION_BIP39

    def update_type_options(self):
        # show the options of the selected type only
        if self.is_bip39():
            for widget in (self.length_label, self.length_entry, self.length_hint, self.charsets_label):
                widget.place_forget()
            for checkbox, _x in self.charset_checkboxes:
                checkbox.place_forget()
            self.words_label.place(x=20, y=self.options_y + 2, anchor="nw")
            self.words_menu.place(x=150, y=self.options_y, anchor="nw")
            self.output_label.configure(text="Derived mnemonic:")
        else:
            self.words_label.place_forget()
            self.words_menu.place_forget()
            self.length_label.place(x=20, y=self.options_y + 2, anchor="nw")
            self.length_entry.place(x=150, y=self.options_y, anchor="nw")
            self.length_hint.place(x=280, y=self.options_y + 3, anchor="nw")
            self.charsets_label.place(x=20, y=self.charsets_y + 2, anchor="nw")
            for checkbox, x in self.charset_checkboxes:
                checkbox.place(x=x, y=self.charsets_y + 4, anchor="nw")
            self.output_label.configure(text="Derived password:")
        self.clear_output()

    def get_params(self):
        """Read and check the inputs, return (domain, login, counter, ptype, length).
        Raises ValueError with a user-readable message."""
        # surrounding whitespace is never part of a domain; the login is used exactly as typed
        domain = self.domain_var.get().strip()
        login = self.login_var.get()
        if domain == "":
            raise ValueError("Please enter a domain.")

        counter_str = self.counter_var.get().strip()
        if not counter_str.isdigit() or not 0 <= int(counter_str) <= MAX_COUNTER:
            raise ValueError("Counter must be an integer: 0, 1, 2...")
        counter = int(counter_str)

        if self.is_bip39():
            ptype = TYPE_BIP39
            length = int(self.words_var.get())
        else:
            ptype = 0
            for var in self.charset_vars.values():
                ptype |= var.get()
            if ptype == 0:
                raise ValueError("Please select at least one character set.")
            length_str = self.length_var.get().strip()
            if not length_str.isdigit() or not MIN_PASSWORD_LENGTH <= int(length_str) <= MAX_PASSWORD_LENGTH:
                raise ValueError(
                    f"Length must be an integer between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH}.")
            length = int(length_str)

        passwordDerivation.validate_params(domain, login, counter, ptype, length)
        return domain, login, counter, ptype, length

    def derive(self):
        self.clear_output()
        try:
            domain, login, counter, ptype, length = self.get_params()
        except ValueError as e:
            self.view.show("ERROR", str(e), "Ok", None, "./pictures_db/error_popup_red.png")
            return
        try:
            password = self.view.controller.seedkeeper_derive_password(
                self.sid, domain, login, counter, ptype, length
            )
        except Exception as e:
            logger.error(f"Failed to derive password: {e}", exc_info=True)
            self.view.show("ERROR", f"Failed to derive password:\n{e}", "Ok", None,
                           "./pictures_db/error_popup_red.png")
            return
        # the parameters may have been edited meanwhile: the trace callbacks then cleared the output
        self.derived_password = password
        self.set_output_visibility(self.output_visible)
        logger.debug("Password derived successfully")

    def clear_output(self):
        self.derived_password = ""
        try:
            self.set_output_visibility(self.output_visible)
        except Exception:
            pass  # widgets not created yet

    def set_output_visibility(self, visible: bool):
        self.output_visible = visible
        set_textbox_visibility(self.output_textbox, self.derived_password, visible)
        self.visibility_button.configure(image=self.eye_off_icon if visible else self.eye_icon)

    def show_output_qr(self):
        if self.derived_password:
            show_qr_code(self.derived_password, self, "Derived password")

    def copy_output(self):
        if self.derived_password:
            copy_to_clipboard(self.view, self.derived_password)

    def close(self):
        # forget the derived password and parameters
        self.derived_password = ""
        self.destroy()
