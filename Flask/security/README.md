# Security Module - Modular Structure

This module provides a comprehensive security and governance framework with a clean, modular architecture.

## Overview

The security module has been refactored from the monolithic `security_governance` structure into a proper modular design following the same patterns as other GEOPOL modules.

## Module Structure

```
Flask/security/
├── __init__.py                  # Main module initialization
├── context.py                  # Security context and dependency injection
├── connectors.py               # Connector factory and management
├── integration.py              # AppContext integration
├── hdx_routes.py               # Legacy HDX routes (backward compatibility)
├── README.md                   # This file
├──
├── connectors/                 # Data connectors
│   ├── __init__.py
│   ├── base_connector.py       # Abstract base connector
│   ├── sanctions_connector.py  # Sanctions data connector
│   ├── corruption_connector.py # Corruption data connector
│   ├── threats_connector.py    # Threat intelligence connector
│   ├── conflicts_connector.py  # Conflict data connector
│   ├── acled_connector.py      # ACLED conflict data connector
│   └── hdx_connector.py        # HDX humanitarian data connector
│
├── routes/                     # Route modules (planned)
│   ├── routes_sanctions.py     # Sanctions API routes
│   ├── routes_corruption.py    # Corruption API routes
│   ├── routes_threats.py       # Threats API routes
│   ├── routes_conflicts.py     # Conflicts API routes
│   └── routes_api.py           # Main security API routes
│
└── tests/                      # Unit tests
    ├── test_context.py          # Security context tests
    ├── test_sanctions_connector.py  # Sanctions connector tests
    └── ...                      # Additional test files
```

## Key Features

### 1. Modular Architecture
- **Separation of Concerns**: Clear separation between connectors, routes, and business logic
- **Dependency Injection**: Uses `SecurityContext` for clean dependency management
- **AppContext Integration**: Seamlessly integrates with the main `AppContext`

### 2. Connector Pattern
- **Base Connector**: Abstract base class with caching and error handling
- **Specialized Connectors**: Each data source has its own connector
- **Caching Support**: Built-in caching with TTL management
- **Error Handling**: Consistent error handling across all connectors

### 3. Route Organization
- **Feature-based Routes**: Routes organized by functional area
- **Consistent API**: Standardized API responses and error formats
- **Health Checks**: Comprehensive health monitoring for all components

### 4. Testing
- **Unit Tests**: Comprehensive unit tests for core components
- **Mock Testing**: Uses mocking for isolated component testing
- **Test Coverage**: Tests for context, connectors, and routes

## API Endpoints

### Main Security API
- `GET /security/api/security/health` - Overall security module health
- `GET /security/api/security/info` - Module information
- `POST /security/api/security/cache/clear` - Clear all caches

### Sanctions API
- `GET /security/api/sanctions` - Get sanctions list
- `GET /security/api/sanctions/search` - Search sanctions
- `GET /security/api/sanctions/<id>` - Get sanction details
- `GET /security/api/sanctions/health` - Sanctions connector health

### Corruption API
- `GET /security/api/corruption` - Get corruption data
- `GET /security/api/corruption/indicators` - Get corruption indicators
- `GET /security/api/corruption/health` - Corruption connector health

### Threats API
- `GET /security/api/threats` - Get threat intelligence
- `GET /security/api/threats/categories` - Get threat categories
- `GET /security/api/threats/health` - Threats connector health

### Conflicts API
- `GET /security/api/conflicts` - Get conflict data
- `GET /security/api/conflicts/regions` - Get conflict regions
- `GET /security/api/conflicts/health` - Conflicts connector health

### HDX API (Legacy)
- `GET /api/hdx/health` - HDX health check
- `GET /api/hdx/summary` - HDX data summary
- `GET /api/hdx/conflict-events` - Conflict events
- `GET /api/hdx/crisis-indicators` - Crisis indicators

## Integration with AppContext

The security module integrates seamlessly with the main `AppContext`:

```python
# In app_factory.py
from .security.integration import init_security

# Initialize security module with AppContext
security_bp = init_security(app_context)
app.register_blueprint(security_bp)
```

The module automatically:
1. Creates a `SecurityContext` from the main `AppContext`
2. Initializes all connectors with proper dependencies
3. Registers all route modules
4. Stores the security context in `app_context.security_governance_module`

## Configuration

Configuration is loaded from the main application configuration with sensible defaults:

```python
# Example configuration in .env or config
SECURITY_SANCTIONS_API_ENDPOINT="https://api.sanctions.example.com"
SECURITY_SANCTIONS_API_KEY="your_api_key"
SECURITY_CORRUPTION_API_ENDPOINT="https://api.corruption.example.com"
SECURITY_CACHE_TTL=3600  # 1 hour default cache
```

## Error Handling

The module implements consistent error handling:

- **API Errors**: Return JSON responses with `success: False` and error details
- **HTTP Status Codes**: Appropriate status codes (200, 400, 500)
- **Logging**: Comprehensive logging for debugging and monitoring
- **Graceful Degradation**: Modules continue to function even if some connectors fail

## Testing

Run tests with:

```bash
# Run all security module tests
python -m unittest discover Flask/security/tests/

# Run specific test
python -m unittest Flask.security.tests.test_context
python -m unittest Flask.security.tests.test_sanctions_connector
```

## Migration from Old Structure

The new structure replaces the old `security_governance` module:

### Old Structure
```python
from security_governance import security_bp, init_security_governance_connectors
app.register_blueprint(security_bp)
init_security_governance_connectors(db_manager)
```

### New Structure
```python
from .security.integration import init_security
security_bp = init_security(app_context)
app.register_blueprint(security_bp)
```

### URL Changes
- Old: `/security-governance/api/sanctions` → New: `/security/api/sanctions`
- Old: `/security-governance/api/corruption` → New: `/security/api/corruption`
- HDX routes remain at `/api/hdx/*` for backward compatibility

## Future Enhancements

- **Additional Connectors**: More data sources as needed
- **Advanced Caching**: Redis/Memcached support
- **Rate Limiting**: API rate limiting
- **Authentication**: API key authentication
- **Webhooks**: Real-time notifications
- **Export Features**: Data export in various formats

## Dependencies

- Flask
- requests
- Standard Python libraries
- AppContext from main application

## License

This module is part of the GEOPOL application and follows the same licensing terms.