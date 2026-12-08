import customtkinter
import logging

import constants
import seedkeeperIdentity
from framePopup import FramePopup
from frameWidgetHeader import FrameWidgetHeader
from frameWidgetScrollableFrame import FrameWidgetScrollableFrame
from utils import (set_entry_visibility, show_qr_code, convert_name_to_photo_image, copy_to_clipboard,
                   update_entry)

logger = logging.getLogger(__name__)

# fields list layout
FIELDS_WIDTH = 690
FIELDS_HEIGHT = 360
TITLE_WIDTH = 150
ENTRY_WIDTH = 420
SHORT_ENTRY_WIDTH = 150  # short values, without QR code & copy buttons
ENTRY_HEIGHT = 32
ROW_PADY = 4


class FrameSeedkeeperShowIdentity(customtkinter.CTkFrame):
    """Details of an identity secret (type 0xC3, see seedkeeperIdentity.py).

    The header fields (label, email, names, title, sex) are readable without exporting the
    secret and always shown; the secret fields are hidden by default (global Show/Hide button).
    Only non-empty fields are shown; significant ones have QR code & copy buttons.
    """

    def __init__(self, master):
        super().__init__(master)

        logger.debug("FrameSeedkeeperShowIdentity init")

        try:
            # Creating new frame
            self.configure(
                width=750, height=600,
                bg_color="whitesmoke", fg_color="whitesmoke"
            )

            # Creating header
            self.header = FrameWidgetHeader(
                "Identity details",
                "password_icon.png",
                frame=self
            )
            self.header.place(relx=0.05, rely=0.05, anchor="nw")

            self.qr_icon = convert_name_to_photo_image("qr_code_icon.png", 24, 24)
            self.copy_icon = convert_name_to_photo_image("copy_icon.png", 24, 24)

            # label (from the header)
            self.label_label = master.create_label("Label:", frame=self)
            self.label_label.place(relx=0.05, rely=0.14, anchor="nw")
            self.label_entry = master.create_entry(frame=self)
            self.label_entry.place(relx=0.05, rely=0.19, anchor="nw")

            # identity fields, rebuilt in update_frame()
            self.fields_area = FrameWidgetScrollableFrame(self, width=FIELDS_WIDTH, height=FIELDS_HEIGHT)
            self.fields_area.place(relx=0.05, rely=0.28, anchor="nw")
            self.secret_entries = []  # entries masked when the secret is hidden

            # action buttons
            self.delete_button = master.create_button(
                text="Delete secret",
                command=lambda: None,  # will be updated in update_frame()
                frame=self
            )
            self.delete_button.place(relx=0.75, rely=0.95, anchor="e")
            self.secret_visible = False  # secrets are hidden by default
            self.exportable = True  # updated in update_frame()
            self.show_button = master.create_button(
                text="Show",
                command=lambda: self.set_secret_visibility(not self.secret_visible),
                frame=self
            )
            self.show_button.place(relx=0.95, rely=0.95, anchor="e")

            self.place(relx=1.0, rely=0.5, anchor="e")

        except Exception as e:
            logger.error(f"FrameSeedkeeperShowIdentity init error: {e}", exc_info=True)

    def _icon_button(self, parent, icon, command):
        return customtkinter.CTkButton(
            parent, width=24, height=24, text="", border_spacing=0, image=icon,
            bg_color="whitesmoke", fg_color="whitesmoke", hover_color="whitesmoke", command=command
        )

    def _add_row(self, row, title, value, secret=False, icons=True, copy_value=None, wide=None):
        """One field: title, read-only entry and (if icons) QR code & copy buttons.

        secret: value from the secret data, masked when the secret is hidden.
        copy_value: value for QR code & copy if different from the displayed value.
        wide: use a full width entry (default: only with icons).
        """
        inner = self.fields_area.inner
        label = customtkinter.CTkLabel(
            inner, text=title, text_color="black", fg_color="whitesmoke", bg_color="whitesmoke",
            width=TITLE_WIDTH, anchor="w",
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=15, weight="normal")
        )
        label.grid(row=row, column=0, sticky="w", pady=ROW_PADY)
        entry = self.master.create_entry(
            frame=inner, width=ENTRY_WIDTH if (icons if wide is None else wide) else SHORT_ENTRY_WIDTH,
            height=ENTRY_HEIGHT
        )
        entry.configure(bg_color="whitesmoke")
        update_entry(entry, value)
        entry.grid(row=row, column=1, sticky="w", pady=ROW_PADY)
        if secret:
            self.secret_entries.append(entry)
        if icons:
            data = copy_value if copy_value is not None else value
            title_text = title.rstrip(":")
            self._icon_button(
                inner, self.qr_icon, lambda: show_qr_code(data, self.master, title_text)
            ).grid(row=row, column=2, padx=(8, 0), pady=ROW_PADY)
            self._icon_button(
                inner, self.copy_icon, lambda: copy_to_clipboard(self, data)
            ).grid(row=row, column=3, padx=(5, 0), pady=ROW_PADY)

    def set_secret_visibility(self, visible: bool):
        # show the secret fields in plaintext or masked; the button proposes the opposite action
        self.secret_visible = visible and self.exportable
        for entry in self.secret_entries:
            set_entry_visibility(entry, self.secret_visible)
        self.show_button.configure(
            text="Hide" if self.secret_visible else "Show",
            state="normal" if self.exportable and self.secret_entries else "disabled"
        )

    def update_frame(self, secret):
        logger.debug(f"update_frame() secret id: {secret.get('id')}")  # do not log personal data
        secret = self.master.controller.decode_identity(secret)
        identity = secret.get('identity')
        self.exportable = secret.get('identity_secret_ok', False)
        error = secret.get('identity_error', "")

        # label: descriptor, else name, else email
        if identity is not None:
            label = seedkeeperIdentity.short_title(identity)
        else:
            label = str(secret.get('label', ""))  # malformed label: show it as decoded by pysatochip
            identity = seedkeeperIdentity.Identity()
        update_entry(self.label_entry, label)

        # rebuild the fields, in natural order, without the empty ones
        for widget in self.fields_area.inner.winfo_children():
            widget.destroy()
        self.secret_entries = []
        i = identity
        rows = [
            # (title, value, secret, icons, copy_value)
            ("Title:", i.honorific_prefix, False, False, None),
            ("Full name:", seedkeeperIdentity.full_name(i) if (
                bool(i.given_name) + bool(i.additional_name) + bool(i.family_name) >= 2) else "",
             bool(i.additional_name), True, None),
            ("Given name:", i.given_name, False, True, None),
            ("Middle name:", i.additional_name, True, True, None),
            ("Family name:", i.family_name, False, True, None),
            ("Email:", i.email, False, True, None),
            ("Phone:", seedkeeperIdentity.format_phone(i), True, True, seedkeeperIdentity.phone_e164(i)),
            ("Extension:", i.tel_extension, True, False, None),
            ("Website:", i.url, True, True, None),
            ("Address line 1:", i.address_line1, True, True, None),
            ("Address line 2:", i.address_line2, True, True, None),
            ("Postal code:", i.postal_code, True, True, None),
            ("City:", i.city, True, True, None),
            ("State/Province:", i.region, True, True, None),
            ("Country:", i.country, True, False, None),
            ("Organization:", i.organization, True, True, None),
            ("Job title:", i.organization_title, True, True, None),
            ("Birthday:", seedkeeperIdentity.format_birthday(i), True, False, None),
            ("Sex:", seedkeeperIdentity.SEX_NAMES.get(i.sex, i.sex), False, False, None),
            ("Language:", i.language, True, False, None),
        ]
        row = 0
        for title, value, is_secret, icons, copy_value in rows:
            if value:
                self._add_row(row, title, value, is_secret, icons, copy_value)
                row += 1
        if not self.exportable:
            # export not allowed or failed: the secret fields are not available
            self._add_row(row, "Other fields:", error or "Failed to export identity",
                          icons=False, wide=True)
            self.secret_entries = []
            row += 1
        self.fields_area.scroll_to_top()

        # secret fields are hidden by default
        self.set_secret_visibility(False)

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
