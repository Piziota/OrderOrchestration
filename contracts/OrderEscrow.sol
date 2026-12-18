// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title OrderEscrow
/// @notice One purchase order per material. The buyer locks AVAX when the
/// order is created; it is released to the supplier when delivery is
/// confirmed. Deploy on Avalanche Fuji testnet only (test AVAX).
/// @dev Status flow: Ordered -> Shipped -> Delivered (payment released).
///      Cancel is only possible before shipping and refunds the buyer.
contract OrderEscrow {
    enum Status { Ordered, Shipped, Delivered, Cancelled }

    struct PurchaseOrder {
        address buyer;
        address payable supplier;
        uint256 amount;       // wei locked in escrow
        string offchainId;    // purchase order id from the backend, e.g. "po-1a2b3c4d"
        Status status;
        uint64 createdAt;
    }

    uint256 public nextId;
    mapping(uint256 => PurchaseOrder) public orders;

    event OrderCreated(uint256 indexed id, string offchainId, address buyer, address supplier, uint256 amount);
    event StatusChanged(uint256 indexed id, Status status);
    event PaymentReleased(uint256 indexed id, address supplier, uint256 amount);

    error NotBuyer();
    error WrongStatus(Status current);
    error NoFunds();

    modifier onlyBuyer(uint256 id) {
        if (msg.sender != orders[id].buyer) revert NotBuyer();
        _;
    }

    /// @notice Create a purchase order and lock msg.value in escrow.
    function createOrder(address payable supplier, string calldata offchainId)
        external payable returns (uint256 id)
    {
        if (msg.value == 0) revert NoFunds();
        id = nextId++;
        orders[id] = PurchaseOrder(msg.sender, supplier, msg.value, offchainId, Status.Ordered, uint64(block.timestamp));
        emit OrderCreated(id, offchainId, msg.sender, supplier, msg.value);
    }

    /// @notice In the demo the backend wallet (the buyer) records shipping.
    function markShipped(uint256 id) external onlyBuyer(id) {
        PurchaseOrder storage po = orders[id];
        if (po.status != Status.Ordered) revert WrongStatus(po.status);
        po.status = Status.Shipped;
        emit StatusChanged(id, Status.Shipped);
    }

    /// @notice Confirms delivery and releases the escrow to the supplier.
    function confirmDelivery(uint256 id) external onlyBuyer(id) {
        PurchaseOrder storage po = orders[id];
        if (po.status != Status.Shipped) revert WrongStatus(po.status);
        po.status = Status.Delivered;
        uint256 amount = po.amount;
        po.amount = 0;
        emit StatusChanged(id, Status.Delivered);
        (bool ok, ) = po.supplier.call{value: amount}("");
        require(ok, "transfer failed");
        emit PaymentReleased(id, po.supplier, amount);
    }

    /// @notice Refund the buyer before anything has shipped.
    function cancel(uint256 id) external onlyBuyer(id) {
        PurchaseOrder storage po = orders[id];
        if (po.status != Status.Ordered) revert WrongStatus(po.status);
        po.status = Status.Cancelled;
        uint256 amount = po.amount;
        po.amount = 0;
        emit StatusChanged(id, Status.Cancelled);
        (bool ok, ) = payable(po.buyer).call{value: amount}("");
        require(ok, "refund failed");
    }
}
