class NoPermissionError(Exception):
    """Exception raised when a user does not have permission to trade or create listings."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        super().__init__(f"User with ID {user_id} does not have permission to trade or create listings.")


class DuplicateListingError(Exception):
    """Exception raised when a user attempts to create a duplicate listing."""

    def __init__(self, user_id: int, trade_domain: str, trade_type: str, trade_intent: str, detail: str):
        self.user_id = user_id
        self.trade_domain = trade_domain
        self.trade_type = trade_type
        self.trade_intent = trade_intent
        self.detail = detail
        super().__init__(
            f"User with ID {user_id} already has a listing with the same parameters: "
            f"domain={trade_domain}, type={trade_type}, intent={trade_intent}, detail={detail}."
        )


class NoAdminUserError(Exception):
    """Exception raised when there are no registered admin users in the system."""

    def __init__(self):
        super().__init__("No registered admin users found. Cannot perform the operation.")


class ListingNotActiveError(Exception):
    """Exception raised when a listing is not active."""

    def __init__(self, listing_id: int):
        self.listing_id = listing_id
        super().__init__(f"Listing with ID {listing_id} is not active.")


class ListingNotFoundError(Exception):
    """Exception raised when a listing is not found in the database."""

    def __init__(self, listing_id: int):
        self.listing_id = listing_id
        super().__init__(f"Listing with ID {listing_id} does not exist.")


class SelfTradeError(Exception):
    """Exception raised when a user attempts to trade with themselves."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        super().__init__(f"User with ID {user_id} cannot trade with themselves.")


class UserNotFoundError(Exception):
    """Exception raised when a user is not found in the database."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        super().__init__(f"User with ID {user_id} does not exist.")


class UserLeaveError(Exception):
    """Exception raised when a user leaves the server during an active trade."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        super().__init__(f"User with ID {user_id} has left the server during an active trade.")


class TicketChannelFullError(Exception):
    """Exception raised when the maximum number of ticket channels has been reached."""

    def __init__(self, max_channels: int):
        self.max_channels = max_channels
        super().__init__(f"The maximum number of ticket channels ({max_channels}) has been reached.")


class TicketChannelCreationError(Exception):
    """Exception raised when a ticket channel cannot be created."""

    def __init__(self):
        super().__init__(f"Failed to create ticket channel")

class TicketChannelNotFoundError(Exception):
    """Exception raised when a ticket channel is not found."""

    def __init__(self, channel_id: int):
        self.channel_id = channel_id
        super().__init__(f"Ticket channel with ID {channel_id} does not exist.")

class TicketNotFoundError(Exception):
    """Exception raised when a ticket is not found in the database."""

    def __init__(self, ticket_id: int):
        self.ticket_id = ticket_id
        super().__init__(f"Ticket with ID {ticket_id} does not exist.")

class TicketNotClosedError(Exception):
    """Exception raised when a ticket is not closed but an operation requires it to be closed."""

    def __init__(self, ticket_id: int):
        self.ticket_id = ticket_id
        super().__init__(f"Ticket with ID {ticket_id} is not closed.")


class TicketDisputeActiveError(Exception):
    """Exception raised when an operation requires the dispute to be resolved first."""

    def __init__(self, ticket_id: int):
        self.ticket_id = ticket_id
        super().__init__(f"Ticket with ID {ticket_id} is still in dispute. Please resolve the dispute first.")