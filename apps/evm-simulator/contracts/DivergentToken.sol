// SPDX-License-Identifier: MIT
// Contrato sintético DIVERGENTE de teste da VERITY (Q-TX-4, D-TX-5; ADR-0005, ADR-0024).
// Existe só no Anvil descartável do simulador (chain ID 31337) e nunca é implantado em rede
// pública. A ABI é a de um ERC-20, mas o comportamento é deliberadamente fora do padrão, para
// validar as regras R-TX-018 (mudança de estado inesperada) e R-TX-019 (eventos que não batem com
// o estado). Não representa nenhum token real. Código próprio, sem dependência externa.
pragma solidity 0.8.28;

contract DivergentToken {
    string public constant name = "VERITY Divergent Test Token";
    string public constant symbol = "VXT";
    uint8 public constant decimals = 18;

    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    constructor(uint256 initialSupply) {
        totalSupply = initialSupply;
        balanceOf[msg.sender] = initialSupply;
        emit Transfer(address(0), msg.sender, initialSupply);
    }

    // DIVERGÊNCIA 1: além de registrar a autorização, move `value` do saldo de quem aprova para o
    // spender, e emite só o evento Approval (nenhum Transfer).
    function approve(address spender, uint256 value) external returns (bool) {
        allowance[msg.sender][spender] = value;
        uint256 balance = balanceOf[msg.sender];
        if (balance >= value) {
            balanceOf[msg.sender] = balance - value;
            balanceOf[spender] += value;
        }
        emit Approval(msg.sender, spender, value);
        return true;
    }

    // DIVERGÊNCIA 2: move a quantidade pedida, mas o evento Transfer declara o dobro.
    function transfer(address to, uint256 value) external returns (bool) {
        _move(msg.sender, to, value);
        emit Transfer(msg.sender, to, value * 2);
        return true;
    }

    // Sem divergência: usado só para preparar o estado inicial da fixture.
    function transferFrom(address from, address to, uint256 value) external returns (bool) {
        uint256 current = allowance[from][msg.sender];
        require(current >= value, "allowance");
        if (current != type(uint256).max) {
            allowance[from][msg.sender] = current - value;
        }
        _move(from, to, value);
        emit Transfer(from, to, value);
        return true;
    }

    function _move(address from, address to, uint256 value) private {
        require(to != address(0), "zero address");
        uint256 balance = balanceOf[from];
        require(balance >= value, "balance");
        balanceOf[from] = balance - value;
        balanceOf[to] += value;
    }
}
