import customtkinter
import logging

import creditCard
from framePopup import FramePopup
from frameWidgetHeader import FrameWidgetHeader
from utils import (set_entry_visibility, show_qr_code, create_qr_button, create_copy_button, copy_to_clipboard,
                   update_entry)

logger = logging.getLogger(__name__)

# card number & security code on a single row: (key, title, x position, entry width)
NUMBER_CSC_FIELDS = [
    ("number", "Card number:", 0.05, 380),
    ("csc", "Security code:", 0.59, 150),  # right edge aligned with the label entry
]
# expiry month & year on a single row: (key, title, x position, entry width)
EXPIRY_FIELDS = [
    ("exp_month", "Exp. month:", 0.05, 150),
    ("exp_year", "Exp. year:", 0.33, 150),
]
# optional secret fields, shown only if not empty: (key, title)
NAME_FIELDS = [
    ("given_name", "Given name:"),
    ("additional_name", "Additional name:"),
    ("family_name", "Family name:"),
]
ROW_STEP = 0.12  # label + entry
LABEL_TO_ENTRY = 0.05


class FrameSeedkeeperShowCreditCard(customtkinter.CTkFrame):
    """Details of a credit card secret (type 0xC2, see creditCard.py).

    The label (descriptor, cardholder name, masked number) comes from the secret header.
    The fields of the secret are hidden by default (global Show/Hide button), each with its
    own QR code and copy to clipboard buttons.
    """

    def __init__(self, master):
        super().__init__(master)

        logger.debug("FrameSeedkeeperShowCreditCard init")

        try:
            # Creating new frame
            self.configure(
                width=750, height=600,
                bg_color="whitesmoke", fg_color="whitesmoke"
            )

            # Creating header
            self.header = FrameWidgetHeader(
                "Credit card details",
                "password_icon.png",
                frame=self
            )
            self.header.place(relx=0.05, rely=0.05, anchor="nw")

            # secret fields: key -> dict(label, entry, qr/copy buttons, relx); values set in update_frame()
            self.fields = {}
            self.values = {}  # decoded (plaintext) values, used for QR code & copy as entries may be masked
            self.secret_visible = False  # secrets are hidden by default
            self.exportable = True  # updated in update_frame()

            rely = 0.14
            # label (from the header: not sensitive)
            self.label_label = master.create_label("Label:", frame=self)
            self.label_label.place(relx=0.05, rely=rely, anchor="nw")
            self.label_entry = master.create_entry(frame=self)
            self.label_entry.place(relx=0.05, rely=rely + LABEL_TO_ENTRY, anchor="nw")
            rely += ROW_STEP

            # card number & security code on one row, then expiry month & year
            for row_fields in (NUMBER_CSC_FIELDS, EXPIRY_FIELDS):
                for key, title, relx, width in row_fields:
                    self._create_field(key, title, relx, rely, width=width)
                rely += ROW_STEP

            # optional names (placed in update_frame() if not empty)
            self.names_rely = rely
            for key, title in NAME_FIELDS:
                self._create_field(key, title, 0.05, None)

            # delete button
            self.delete_button = master.create_button(
                text="Delete secret",
                command=lambda: None,  # will be updated in update_frame()
                frame=self
            )
            self.delete_button.place(relx=0.75, rely=0.95, anchor="e")
            # show/hide all secret fields
            self.show_button = master.create_button(
                text="Show",
                command=lambda: self.set_secret_visibility(not self.secret_visible),
                frame=self
            )
            self.show_button.place(relx=0.95, rely=0.95, anchor="e")

            self.place(relx=1.0, rely=0.5, anchor="e")

        except Exception as e:
            logger.error(f"FrameSeedkeeperShowCreditCard init error: {e}", exc_info=True)

    def _create_field(self, key, title, relx, rely, width=555):
        # field title with QR code & copy buttons, and a (masked) entry below
        label = self.master.create_label(title, frame=self)
        qr_button = create_qr_button(
            self, label,
            command=lambda k=key, t=title.rstrip(":"): self._show_qr(k, t)
        )
        copy_button = create_copy_button(self, qr_button, command=lambda k=key: self._copy(k))
        entry = self.master.create_entry(frame=self, width=width)
        self.fields[key] = {
            'label': label, 'entry': entry, 'qr': qr_button, 'copy': copy_button,
            'relx': relx,
        }
        if rely is not None:
            self._place_field(key, rely)

    def _place_field(self, key, rely):
        field = self.fields[key]
        field['label'].place(relx=field['relx'], rely=rely, anchor="nw")
        field['entry'].place(relx=field['relx'], rely=rely + LABEL_TO_ENTRY, anchor="nw")

    def _hide_field(self, key):
        # the icon buttons are placed relative to the label, so they are hidden with it
        field = self.fields[key]
        field['label'].place_forget()
        field['entry'].place_forget()

    def _show_qr(self, key, title):
        value = self.values.get(key, "")
        if value and self.exportable:
            show_qr_code(value, self.master, title)

    def _copy(self, key):
        value = self.values.get(key, "")
        if value and self.exportable:
            copy_to_clipboard(self, value)

    def set_secret_visibility(self, visible: bool):
        # show all secret fields in plaintext or masked; the button proposes the opposite action
        # an error message (e.g. 'export not allowed') is not a secret: always shown, with button disabled
        visible = visible or not self.exportable
        self.secret_visible = visible
        for field in self.fields.values():
            set_entry_visibility(field['entry'], visible)
        self.show_button.configure(
            text="Hide" if visible and self.exportable else "Show",
            state="normal" if self.exportable else "disabled"
        )

    def update_frame(self, secret):
        logger.debug(f"update_frame() secret id: {secret.get('id')}")  # do not log card data
        secret = self.master.controller.decode_credit_card(secret)

        # label, from the header
        label_dict = secret.get('cc_label')
        if label_dict is not None:
            label = creditCard.label_title(label_dict)
        else:
            label = str(secret.get('label', ""))  # malformed label: show it as decoded by pysatochip
        update_entry(self.label_entry, label)

        # secret fields
        cc_data = secret.get('cc_data')
        self.exportable = cc_data is not None
        if cc_data is not None:
            exp = cc_data.get('exp', "")
            self.values = {
                'number': cc_data.get('number', ""),
                'exp_month': exp[:2],
                'exp_year': exp[2:],
                'csc': cc_data.get('csc', ""),
                'given_name': cc_data.get('given_name', ""),
                'additional_name': cc_data.get('additional_name', ""),
                'family_name': cc_data.get('family_name', ""),
            }
        else:
            # export not allowed or failed: show the reason in the card number field
            self.values = {key: "" for key in self.fields}
            self.values['number'] = secret.get('cc_error') or "Failed to export credit card"

        for key, field in self.fields.items():
            value = self.values.get(key, "")
            if key == 'number' and self.exportable:
                value = creditCard.format_number(value)  # display only, copy/QR use the raw digits
            update_entry(field['entry'], value)
            state = "normal" if self.exportable else "disabled"
            for button in ('qr', 'copy'):
                field[button].configure(state=state)
        # all fields are hidden by default
        self.set_secret_visibility(False)

        # optional names: shown only if not empty
        rely = self.names_rely
        for key, _title in NAME_FIELDS:
            if self.values.get(key):
                self._place_field(key, rely)
                rely += ROW_STEP
            else:
                self._hide_field(key)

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
