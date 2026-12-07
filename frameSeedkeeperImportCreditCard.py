import customtkinter
import logging

from frameWidgetHeader import FrameWidgetHeader
from creditCard import MIN_NUMBER_DIGITS, MAX_NUMBER_DIGITS, MIN_CSC_DIGITS, MAX_CSC_DIGITS

logger = logging.getLogger(__name__)

ENTRY_RELX = 0.30
ENTRY_WIDTH = 450


class FrameSeedkeeperImportCreditCard(customtkinter.CTkFrame):
    """Import a credit card into the Seedkeeper (type 0xC2, see creditCard.py)."""

    def __init__(self, master):
        super().__init__(master)

        logger.debug("FrameSeedkeeperImportCreditCard init")

        try:
            # Creating new frame
            self.configure(
                width=750, height=600,
                bg_color="whitesmoke", fg_color="whitesmoke"
            )

            # Creating header
            self.header = FrameWidgetHeader(
                "Import credit card", "password_icon.png",
                frame=self
            )
            self.header.place(relx=0.05, rely=0.05, anchor="nw")

            # label (descriptor)
            rely = 0.20
            self.label = master.create_label("Label:", frame=self)
            self.label.place(relx=0.05, rely=rely, anchor="nw")
            self.label_entry = master.create_entry(frame=self, width=ENTRY_WIDTH)
            self.label_entry.configure(placeholder_text="Enter label (optional)")
            self.label_entry.place(relx=ENTRY_RELX, rely=rely, anchor="nw")

            # cardholder name
            rely += 0.10
            self.name_label = master.create_label("Cardholder name:", frame=self)
            self.name_label.place(relx=0.05, rely=rely, anchor="nw")
            self.name_entry = master.create_entry(frame=self, width=ENTRY_WIDTH)
            self.name_entry.configure(placeholder_text="As embossed on the card (optional)")
            self.name_entry.place(relx=ENTRY_RELX, rely=rely, anchor="nw")

            # card number
            rely += 0.10
            self.number_label = master.create_label("Card number*:", frame=self)
            self.number_label.place(relx=0.05, rely=rely, anchor="nw")
            self.number_entry = master.create_entry(frame=self, width=ENTRY_WIDTH)
            self.number_entry.configure(
                placeholder_text=f"{MIN_NUMBER_DIGITS} to {MAX_NUMBER_DIGITS} digits"
            )
            self.number_entry.place(relx=ENTRY_RELX, rely=rely, anchor="nw")

            # expiry date: month / year
            rely += 0.10
            self.exp_label = master.create_label("Expiry date:", frame=self)
            self.exp_label.place(relx=0.05, rely=rely, anchor="nw")
            self.exp_month_entry = master.create_entry(frame=self, width=70)
            self.exp_month_entry.configure(placeholder_text="MM")
            self.exp_month_entry.place(relx=ENTRY_RELX, rely=rely, anchor="nw")
            self.exp_separator_label = master.create_label("/", frame=self)
            self.exp_separator_label.place(in_=self.exp_month_entry, relx=1.0, x=10, rely=0.5, anchor="w")
            self.exp_year_entry = master.create_entry(frame=self, width=70)
            self.exp_year_entry.configure(placeholder_text="YY")
            self.exp_year_entry.place(in_=self.exp_month_entry, relx=1.0, x=30, rely=0, anchor="nw")

            # card security code
            rely += 0.10
            self.csc_label = master.create_label("Security code:", frame=self)
            self.csc_label.place(relx=0.05, rely=rely, anchor="nw")
            self.csc_entry = master.create_entry(frame=self, width=170)
            self.csc_entry.configure(placeholder_text=f"CSC ({MIN_CSC_DIGITS}-{MAX_CSC_DIGITS} digits)")
            self.csc_entry.place(relx=ENTRY_RELX, rely=rely, anchor="nw")

            # action buttons
            def _save_credit_card_to_card():
                try:
                    logger.debug("Saving credit card to card")  # do not log card data
                    sid, fingerprint = master.controller.import_credit_card(
                        self.label_entry.get(),
                        self.name_entry.get(),
                        self.number_entry.get(),
                        self.exp_month_entry.get(),
                        self.exp_year_entry.get(),
                        self.csc_entry.get(),
                    )
                    # do not keep card data in the (cached) frame
                    self.clear_entries()
                    master.show(
                        "SUCCESS",
                        f"Credit card saved successfully!\nID: {sid}",
                        "Ok", master.show_seedkeeper_list_secrets,
                        "./pictures_db/success_popup_green.png"
                    )

                except Exception as e:
                    logger.error(f"Failed to save credit card to card: {e}", exc_info=True)
                    master.show(
                        "ERROR",
                        f"Failed to import credit card: \n{e}",
                        "Ok", None,
                        "./pictures_db/error_popup_red.png"
                    )

            def _cancel():
                self.clear_entries()
                master.show_import_secret()

            self.save_button = master.create_button(
                "Save",
                command=_save_credit_card_to_card,
                frame=self
            )
            self.save_button.place(relx=0.85, rely=0.95, anchor="center")

            self.cancel_button = master.create_button(
                "Cancel",
                command=_cancel,
                frame=self
            )
            self.cancel_button.place(relx=0.65, rely=0.95, anchor="center")

            # place frame
            self.place(relx=1.0, rely=0.5, anchor="e")

        except Exception as e:
            logger.error(f"Init error : {e}", exc_info=True)

    def clear_entries(self):
        for entry in (self.label_entry, self.name_entry, self.number_entry,
                      self.exp_month_entry, self.exp_year_entry, self.csc_entry):
            entry.delete(0, "end")
        # restore placeholders (only shown when the entry has no focus)
        self.focus_set()
