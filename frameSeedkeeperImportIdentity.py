import calendar
import customtkinter
import logging

import constants
from frameWidgetHeader import FrameWidgetHeader
from frameWidgetScrollableFrame import FrameWidgetScrollableFrame
from seedkeeperIdentity import HONORIFIC, NAME_ORDERS

logger = logging.getLogger(__name__)

NOT_SET = "Not set"
# dropdown options -> stored values
HONORIFIC_OPTIONS = {NOT_SET: "", **{key: key for key in HONORIFIC if key}}  # (python 3.8: no dict |)
SEX_OPTIONS = {NOT_SET: "", "Male": "M", "Female": "F", "Other (X)": "X"}
NAME_ORDER_OPTIONS = [option for option, _family_first, _no_space in NAME_ORDERS]
DAY_UNKNOWN = "Day"
MONTH_UNKNOWN = "Month"
DAY_OPTIONS = [DAY_UNKNOWN] + [str(d) for d in range(1, 32)]
MONTH_OPTIONS = [MONTH_UNKNOWN] + list(calendar.month_name[1:])

# form layout (grid of 2 columns of label + widget pairs)
FORM_WIDTH = 690
FORM_HEIGHT = 425
LABEL_WIDTH = 125
WIDGET_WIDTH = 200
COLUMN_GAP = 20
SPAN_WIDTH = WIDGET_WIDTH + COLUMN_GAP + LABEL_WIDTH + WIDGET_WIDTH  # widget spanning both columns
ENTRY_HEIGHT = 32
ROW_PADY = 4


class FrameSeedkeeperImportIdentity(customtkinter.CTkFrame):
    """Import an identity into the Seedkeeper (type 0xC3, see seedkeeperIdentity.py)."""

    def __init__(self, master):
        super().__init__(master)

        logger.debug("FrameSeedkeeperImportIdentity init")

        try:
            # Creating new frame
            self.configure(
                width=750, height=600,
                bg_color="whitesmoke", fg_color="whitesmoke"
            )

            # Creating header
            self.header = FrameWidgetHeader(
                "Import identity", "password_icon.png",
                frame=self
            )
            self.header.place(relx=0.05, rely=0.05, anchor="nw")

            # scrollable form
            self.form = FrameWidgetScrollableFrame(self, width=FORM_WIDTH, height=FORM_HEIGHT)
            self.form.place(relx=0.05, rely=0.16, anchor="nw")
            self.inner = self.form.inner
            self.inner.grid_columnconfigure(2, minsize=COLUMN_GAP)
            self.row = 0
            self.entries = {}  # key -> CTkEntry
            self.options = {}  # key -> (StringVar, default option, options dict or None)

            self._add_section("Profile")
            self._add_entry("label", "Label*:", 0, span=True, placeholder="e.g. Personal, Work (required)")
            self._next_row()
            self._add_entry("email", "Email:", 0, span=True, placeholder="e.g. jane.doe@example.com")
            self._next_row()

            self._add_section("Name")
            self._add_option("honorific_prefix", "Title:", 0, HONORIFIC_OPTIONS)
            self._add_option("name_order", "Name order:", 1, NAME_ORDER_OPTIONS)
            self._next_row()
            self._add_entry("given_name", "Given name:", 0)
            self._add_entry("family_name", "Family name:", 1)
            self._next_row()
            self._add_entry("additional_name", "Middle name:", 0)
            self._next_row()

            self._add_section("Contact")
            self._add_label("Phone:", 0)
            phone_frame = self._add_cell_frame(0)
            self._add_entry("tel_country_code", None, 0, width=55, placeholder="+32", frame=phone_frame)
            self._add_entry("tel_national", None, 0, width=WIDGET_WIDTH - 55 - 6, placeholder="470 12 34 56",
                            frame=phone_frame)
            self._add_entry("tel_extension", "Extension:", 1, placeholder="digits (optional)")
            self._next_row()
            self._add_entry("url", "Website:", 0, span=True, placeholder="e.g. https://example.com")
            self._next_row()

            self._add_section("Address")
            self._add_entry("address_line1", "Address line 1:", 0, span=True, placeholder="Street and number")
            self._next_row()
            self._add_entry("address_line2", "Address line 2:", 0, span=True,
                            placeholder="Apartment, building, floor... (optional)")
            self._next_row()
            self._add_entry("postal_code", "Postal code:", 0)
            self._add_entry("city", "City:", 1)
            self._next_row()
            self._add_entry("region", "State/Province:", 0)
            self._add_entry("country", "Country:", 1, width=70, placeholder="e.g. BE")
            self._next_row()

            self._add_section("Organization")
            self._add_entry("organization", "Organization:", 0)
            self._add_entry("organization_title", "Job title:", 1)
            self._next_row()

            self._add_section("Personal")
            self._add_label("Birthday:", 0)
            bday_frame = self._add_cell_frame(0, span=True)
            self._add_option("bday_day", None, 0, DAY_OPTIONS, width=75, frame=bday_frame)
            self._add_option("bday_month", None, 0, MONTH_OPTIONS, width=120, frame=bday_frame)
            self._add_entry("bday_year", None, 0, width=70, placeholder="Year", frame=bday_frame)
            self._next_row()
            self._add_option("sex", "Sex:", 0, SEX_OPTIONS)
            self._add_entry("language", "Language:", 1, width=70, placeholder="e.g. fr")
            self._next_row()

            # action buttons
            def _save_identity_to_card():
                try:
                    logger.debug("Saving identity to card")  # do not log personal data
                    sid, fingerprint = master.controller.import_identity(self.get_values())
                    # do not keep personal data in the (cached) frame
                    self.clear_form()
                    master.show(
                        "SUCCESS",
                        f"Identity saved successfully!\nID: {sid}",
                        "Ok", master.show_seedkeeper_list_secrets,
                        "./pictures_db/success_popup_green.png"
                    )
                except Exception as e:
                    logger.error(f"Failed to save identity to card: {e}", exc_info=True)
                    master.show(
                        "ERROR",
                        f"Failed to import identity: \n{e}",
                        "Ok", None,
                        "./pictures_db/error_popup_red.png"
                    )

            def _cancel():
                self.clear_form()
                master.show_import_secret()

            self.save_button = master.create_button("Save", command=_save_identity_to_card, frame=self)
            self.save_button.place(relx=0.85, rely=0.95, anchor="center")

            self.cancel_button = master.create_button("Cancel", command=_cancel, frame=self)
            self.cancel_button.place(relx=0.65, rely=0.95, anchor="center")

            # place frame
            self.place(relx=1.0, rely=0.5, anchor="e")

        except Exception as e:
            logger.error(f"Init error : {e}", exc_info=True)

    # form building helpers: column 0 = left (grid columns 0-1), column 1 = right (grid columns 3-4)

    def _next_row(self):
        self.row += 1

    def _add_section(self, title):
        label = customtkinter.CTkLabel(
            self.inner, text=title, text_color="black", fg_color="whitesmoke", bg_color="whitesmoke",
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=16, weight="bold")
        )
        label.grid(row=self.row, column=0, columnspan=5, sticky="w", pady=(10 if self.row else 0, 2))
        self._next_row()

    def _add_label(self, text, column):
        label = customtkinter.CTkLabel(
            self.inner, text=text, text_color="black", fg_color="whitesmoke", bg_color="whitesmoke",
            width=LABEL_WIDTH, anchor="w",
            font=customtkinter.CTkFont(family=constants.FONT_FAMILY, size=14, weight="normal")
        )
        label.grid(row=self.row, column=3 * column, sticky="w", pady=ROW_PADY)

    def _add_cell_frame(self, column, span=False):
        # frame holding several widgets side by side in a cell
        frame = customtkinter.CTkFrame(self.inner, fg_color="whitesmoke", bg_color="whitesmoke")
        frame.grid(row=self.row, column=3 * column + 1, columnspan=4 if span else 1, sticky="w", pady=ROW_PADY)
        return frame

    def _grid_or_pack(self, widget, column, span, frame):
        if frame is not None:
            widget.pack(side="left", padx=(0, 6))
        else:
            widget.grid(row=self.row, column=3 * column + 1, columnspan=4 if span else 1, sticky="w",
                        pady=ROW_PADY)

    def _add_entry(self, key, label, column, span=False, width=None, placeholder="", frame=None):
        if label:
            self._add_label(label, column)
        entry = self.master.create_entry(
            frame=frame if frame is not None else self.inner,
            width=width or (SPAN_WIDTH if span else WIDGET_WIDTH), height=ENTRY_HEIGHT
        )
        entry.configure(bg_color="whitesmoke")
        if placeholder:
            entry.configure(placeholder_text=placeholder)
        self._grid_or_pack(entry, column, span, frame)
        # keep the focused entry visible when moving with the keyboard
        entry.bind("<FocusIn>", lambda _event, w=entry: self.form.scroll_into_view(w), add="+")
        self.entries[key] = entry

    def _add_option(self, key, label, column, options, width=None, frame=None):
        # options: list of options, or dict {option: value}
        if label:
            self._add_label(label, column)
        option_list = list(options)
        variable, menu = self.master.create_option_list(
            frame if frame is not None else self.inner, option_list, width=width or WIDGET_WIDTH
        )
        menu.configure(height=ENTRY_HEIGHT, bg_color="whitesmoke")
        self._grid_or_pack(menu, column, False, frame)
        self.options[key] = (variable, option_list[0], options if isinstance(options, dict) else None)

    def get_values(self):
        # text of all fields, as expected by seedkeeperIdentity.build_identity()
        values = {key: entry.get() for key, entry in self.entries.items()}
        for key, (variable, _default, mapping) in self.options.items():
            values[key] = mapping[variable.get()] if mapping is not None else variable.get()
        # birthday dropdowns: 'Day' / 'Month' mean unknown
        day = values['bday_day']
        values['bday_day'] = "" if day == DAY_UNKNOWN else day
        month = values['bday_month']
        values['bday_month'] = "" if month == MONTH_UNKNOWN else str(MONTH_OPTIONS.index(month))
        return values

    def clear_form(self):
        for entry in self.entries.values():
            entry.delete(0, "end")
        for variable, default, _mapping in self.options.values():
            variable.set(default)
        self.form.scroll_to_top()
        # restore placeholders (only shown when the entry has no focus)
        self.focus_set()
